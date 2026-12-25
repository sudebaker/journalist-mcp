package main

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"sort"
	"strings"
	"testing"

	"github.com/mark3labs/mcp-go/server"
	"github.com/sudebaker/journalist-mcp/internal/config"
)

// Load the actual shipped toolsets with deterministic, non-executing tool fixtures.
func toolsetFixture(t *testing.T, withToolsets bool) (string, []string) {
	t.Helper()
	dir := t.TempDir()
	path := filepath.Join(dir, "config.yaml")
	procurement := []string{
		"procurement_coverage", "procurement_search", "procurement_contract",
		"procurement_party", "procurement_evidence", "procurement_supplier_profile",
		"procurement_concentration", "procurement_split_detection",
		"procurement_price_comparison", "procurement_anomalies",
	}
	names := append(append([]string{}, procurement...), "echo", "boe_search", "borme_search", "bdns_search", "procurement_company_dossier", "procurement_company_discovery")
	if withToolsets {
		names = append(names, "institutional_ads")
	}
	var yaml strings.Builder
	yaml.WriteString("tools:\n")
	for _, name := range names {
		yaml.WriteString("  - name: " + name + "\n    command: python3\n")
	}
	if err := os.WriteFile(path, []byte(yaml.String()), 0600); err != nil {
		t.Fatal(err)
	}
	if withToolsets {
		data, err := os.ReadFile("../../configs/toolsets.yaml")
		if err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(dir, "toolsets.yaml"), data, 0600); err != nil {
			t.Fatal(err)
		}
	}
	sort.Strings(procurement)
	return path, procurement
}

func toolsetRPC(t *testing.T, s *server.MCPServer, message string) []byte {
	t.Helper()
	data, err := json.Marshal(s.HandleMessage(context.Background(), json.RawMessage(message)))
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func TestToolsetControlsBuiltinRegistration(t *testing.T) {
	path, procurement := toolsetFixture(t, true)
	cases := []struct {
		name, selection string
		want            []string
	}{
		{"procurement", "procurement", procurement},
		{"ads", "advertising-research", []string{"institutional_ads"}},
		{"procurement research", "procurement-research", append(append([]string{}, procurement...), "borme_search", "bdns_search", "procurement_company_dossier", "procurement_company_discovery")},
		{"default implicit", "", []string{"echo"}},
		{"default explicit", "default", []string{"echo"}},
		{"osint", "osint-es", []string{"boe_search", "borme_search", "bdns_search", config.InvestigationToolName}},
		{"ocu", "ocu-investigacion", []string{"boe_search", "borme_search", "bdns_search", config.InvestigationToolName}},
		{"union without builtin", "procurement, default", append(append([]string{}, procurement...), "echo")},
		{"union with builtin", "procurement, osint-es", append(append([]string{}, procurement...), "boe_search", "borme_search", "bdns_search", config.InvestigationToolName)},
		{"unknown selection", "does-not-exist", []string{}},
		{"unknown plus procurement", "does-not-exist,procurement", procurement},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			t.Setenv("MCP_TOOLSET", tc.selection)
			cfg, err := config.Load(path)
			if err != nil {
				t.Fatal(err)
			}
			s := server.NewMCPServer("test", "test", server.WithToolCapabilities(true))
			for _, tool := range cfg.Tools {
				registerTool(s, nil, tool)
			}
			registerInvestigationTool(s, cfg, nil)

			// Check the actual protocol response, not merely a configuration flag.
			list := toolsetRPC(t, s, `{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}`)
			var response struct {
				Result *struct {
					Tools []struct {
						Name string `json:"name"`
					} `json:"tools"`
				} `json:"result"`
			}
			if err := json.Unmarshal(list, &response); err != nil || response.Result == nil {
				t.Fatalf("invalid tools/list response: %s (%v)", list, err)
			}
			got := []string{}
			for _, tool := range response.Result.Tools {
				got = append(got, tool.Name)
			}
			sort.Strings(got)
			want := append([]string{}, tc.want...)
			sort.Strings(want)
			if !reflect.DeepEqual(got, want) {
				t.Fatalf("tools/list: got %v, want %v", got, want)
			}

			if !cfg.InvestigationEnabled {
				call := toolsetRPC(t, s, `{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"journalist_investigate","arguments":{"target":"fixture"}}}`)
				var rejected struct {
					Error *struct {
						Code    int    `json:"code"`
						Message string `json:"message"`
					} `json:"error"`
				}
				if err := json.Unmarshal(call, &rejected); err != nil || rejected.Error == nil ||
					rejected.Error.Code != -32602 || !strings.Contains(rejected.Error.Message, "not found") {
					t.Fatalf("disabled built-in must reject direct calls: %s (%v)", call, err)
				}
			} else if s.GetTool(config.InvestigationToolName) == nil {
				t.Fatal("explicitly allowed built-in was not registered")
			}
		})
	}
}

func TestExplicitToolsetRequiresDefinitionFile(t *testing.T) {
	path, _ := toolsetFixture(t, false)
	t.Setenv("MCP_TOOLSET", "procurement")
	if _, err := config.Load(path); err == nil || !strings.Contains(err.Error(), "MCP_TOOLSET") {
		t.Fatalf("missing toolsets.yaml must fail closed, got %v", err)
	}

	t.Setenv("MCP_TOOLSET", "")
	cfg, err := config.Load(path)
	if err != nil {
		t.Fatal(err)
	}
	if !cfg.InvestigationEnabled || len(cfg.Tools) != 14 {
		t.Fatal("standalone configuration without explicit selection must retain legacy behavior")
	}
}
