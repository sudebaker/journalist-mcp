package prompts

import (
	"context"
	"encoding/json"
	"os"
	"strings"
	"testing"

	"github.com/mark3labs/mcp-go/server"
	"github.com/sudebaker/journalist-mcp/internal/config"
	"gopkg.in/yaml.v3"
)

func TestResearchPromptsWire(t *testing.T) {
	raw, err := os.ReadFile("../../configs/research-prompts.yaml")
	if err != nil {
		t.Fatal(err)
	}
	var cfg config.Config
	dec := yaml.NewDecoder(strings.NewReader(string(raw)))
	dec.KnownFields(true)
	if err := dec.Decode(&cfg); err != nil {
		t.Fatal(err)
	}
	cases := map[string][]string{
		"fraccionamiento": {"procurement_split_detection", "CPV", "umbral", "solapan"},
		"concurrencia":    {"include_bidders=true", "exclusión", "transiciones", "UTE"},
		"empresas":        {"procurement_company_discovery", "procurement_company_dossier", "BORME nominal", "BDNS"},
		"publicidad":      {"institutional_ads", "agencia", "IVA", "subtotales", "filter_totals", "sin paginar", "next_offset", "No envíes limit"},
		"ejecucion":       {"procurement_contract", "prórroga", "liquidación", "base original"},
	}
	if len(cfg.Prompts) != len(cases) {
		t.Fatal("unexpected prompt count")
	}
	srv := server.NewMCPServer("test", "1", server.WithPromptCapabilities(true))
	RegisterPrompts(srv, cfg.Prompts)
	rpc := func(method string, params map[string]any, target any) {
		t.Helper()
		req, err := json.Marshal(map[string]any{"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
		if err != nil {
			t.Fatal(err)
		}
		data, err := json.Marshal(srv.HandleMessage(context.Background(), req))
		if err != nil {
			t.Fatal(err)
		}
		var envelope struct{ Result json.RawMessage }
		if err := json.Unmarshal(data, &envelope); err != nil || len(envelope.Result) == 0 {
			t.Fatalf("unexpected %s response: %s", method, data)
		}
		if err := json.Unmarshal(envelope.Result, target); err != nil {
			t.Fatal(err)
		}
	}
	var list struct {
		Prompts []struct {
			Name      string
			Arguments []any
		}
	}
	rpc("prompts/list", map[string]any{}, &list)
	if len(list.Prompts) != len(cases) {
		t.Fatal("incomplete catalog")
	}
	for _, p := range list.Prompts {
		key := strings.TrimSuffix(strings.TrimPrefix(p.Name, "investigacion_"), "_v1")
		checks, ok := cases[key]
		if !ok || p.Name != "investigacion_"+key+"_v1" || len(p.Arguments) != 0 {
			t.Fatal(p.Name)
		}
		delete(cases, key)
		var reply struct {
			Messages []struct {
				Role    string
				Content struct{ Type, Text string }
			}
		}
		rpc("prompts/get", map[string]any{"name": p.Name, "arguments": map[string]string{}}, &reply)
		if len(reply.Messages) != 1 {
			t.Fatal(p.Name)
		}
		msg := reply.Messages[0]
		text := msg.Content.Text
		if msg.Role != "user" || msg.Content.Type != "text" || len(text) > 8192 || strings.Contains(text, "{{") {
			t.Fatal(p.Name)
		}
		for _, word := range append(checks, "español", "referencias", "límites", "fallo", "sin consultar") {
			if !strings.Contains(text, word) {
				t.Errorf("%s missing %q", p.Name, word)
			}
		}
	}
}
