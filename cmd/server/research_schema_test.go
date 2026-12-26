package main

import (
	"context"
	"encoding/json"
	"os"
	"reflect"
	"strings"
	"testing"

	"github.com/mark3labs/mcp-go/server"
	"github.com/sudebaker/journalist-mcp/internal/config"
	"gopkg.in/yaml.v3"
)

func TestResearchSchemaWire(t *testing.T) {
	read := func(path string, dst any) {
		t.Helper()
		data, err := os.ReadFile("../../" + path)
		if err != nil {
			t.Fatal(err)
		}
		if err = yaml.Unmarshal(data, dst); err != nil {
			t.Fatal(err)
		}
	}
	var catalog struct {
		Toolsets map[string]struct{ Tools []string }
	}
	read("configs/toolsets.yaml", &catalog)
	srv := server.NewMCPServer("test", "1", server.WithToolCapabilities(false))
	expected := map[string]config.ToolConfig{}
	for _, set := range []string{"procurement-research", "advertising-research"} {
		for _, name := range catalog.Toolsets[set].Tools {
			var cfg config.ToolConfig
			read("tools/"+name+"/tool.yaml", &cfg)
			expected[name] = cfg
			registerTool(srv, nil, cfg)
		}
	}
	if len(expected) != 15 {
		t.Fatal("unexpected catalog size", len(expected))
	}
	// Exercise root constraints beyond the three currently closed schemas.
	var fixture config.ToolConfig
	if err := yaml.Unmarshal([]byte("name: fixture\ninput_schema: {type: object, properties: {x: {type: string, maxLength: 3}}, anyOf: [{required: [x]}], minProperties: 1}"), &fixture); err != nil {
		t.Fatal(err)
	}
	registerTool(srv, nil, fixture)
	expected[fixture.Name] = fixture
	req := json.RawMessage(`{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}`)
	body, err := json.Marshal(srv.HandleMessage(context.Background(), req))
	if err != nil {
		t.Fatal(err)
	}
	var response struct {
		Result struct {
			Tools []struct {
				Name, Description string
				InputSchema       map[string]any
			}
		}
	}
	if err = json.Unmarshal(body, &response); err != nil {
		t.Fatal(err)
	}
	for _, tool := range response.Result.Tools {
		cfg, ok := expected[tool.Name]
		if !ok {
			t.Fatal("unexpected tool", tool.Name)
		}
		delete(expected, tool.Name)
		wire, err := json.Marshal(cfg.InputSchema)
		if err != nil {
			t.Fatal(err)
		}
		var schema map[string]any
		if err = json.Unmarshal(wire, &schema); err != nil {
			t.Fatal(err)
		}
		if !reflect.DeepEqual(schema, tool.InputSchema) || tool.Description != cfg.Description {
			t.Errorf("%s: manifest differs from tools/list", tool.Name)
		}
		if tool.Name == "fixture" {
			continue
		}
		// Simulate a converter that keeps descriptions but loses bounds, enums
		// and additionalProperties. Never rely on those keywords for this advice.
		visible := tool.Description
		for key, value := range tool.InputSchema["properties"].(map[string]any) {
			text, _ := value.(map[string]any)["description"].(string)
			if text == "" {
				t.Errorf("%s.%s lacks portable guidance", tool.Name, key)
			}
			visible += " " + text
		}
		hints := map[string][]string{
			"institutional_ads":             {"No admite limit", "10 filas", "filter_totals", "sin paginar", "next_offset", "0–40000"},
			"procurement_search":            {"next_arguments", "cursor", "1–50"},
			"procurement_party":             {"next_arguments", "cursor", "1–50"},
			"procurement_concentration":     {"include_bidders=true", "sin paginación", "transiciones"},
			"procurement_company_discovery": {"next_cursor", "1–5", "candidate_count"},
			"procurement_company_dossier":   {"1–5", "sin paginación", "scheme_review"},
		}
		for _, phrase := range hints[tool.Name] {
			if !strings.Contains(visible, phrase) {
				t.Errorf("%s lost %q", tool.Name, phrase)
			}
		}
	}
	if len(expected) > 0 {
		for name := range expected {
			t.Errorf("missing %s", name)
		}
	}
}
