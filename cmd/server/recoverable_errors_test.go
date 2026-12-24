package main

import (
	"encoding/json"
	"os/exec"
	"strings"
	"testing"
	"time"

	"github.com/mark3labs/mcp-go/server"
	"github.com/sudebaker/journalist-mcp/internal/config"
	"github.com/sudebaker/journalist-mcp/internal/executor"
)

func TestProcurementRecoverableErrorsThroughMCP(t *testing.T) {
	if _, err := exec.LookPath("python3"); err != nil {
		t.Skip("Python tool entrypoints require python3")
	}
	t.Setenv("PROCUREMENT_READ_DATABASE_URL", "")
	tools, err := config.DiscoverToolsFromDirectory("../../tools")
	if err != nil {
		t.Fatal(err)
	}
	cfg := &config.Config{}
	cfg.Execution.WorkingDir = t.TempDir()
	cfg.Execution.DefaultTimeout = 10 * time.Second
	cfg.Execution.MaxConcurrency = 1
	for _, tool := range tools {
		if tool.Name == "procurement_party" || tool.Name == "procurement_evidence" {
			cfg.Tools = append(cfg.Tools, tool)
		}
	}
	if len(cfg.Tools) != 2 {
		t.Fatalf("expected two real manifest entrypoints, got %d", len(cfg.Tools))
	}
	runner := executor.New(cfg)
	defer runner.Close()
	s := server.NewMCPServer("test", "test", server.WithToolCapabilities(true))
	for _, tool := range cfg.Tools {
		registerTool(s, runner, tool)
	}
	// A registered handler whose tool is absent from the executor configuration
	// represents an internal dispatch failure, not a correctable argument error.
	registerTool(s, runner, config.ToolConfig{Name: "internal_failure"})

	cases := []struct {
		name, tool, args, guidance string
		recoverable               bool
	}{
		{"missing periods", "procurement_party",
			`{"dataset":"placsp_minor","scheme":"ID_PLATAFORMA","identifier":"fixture"}`,
			"recommended_analysis_periods", true},
		{"missing schema field", "procurement_party",
			`{"dataset":"placsp_minor","identifier":"fixture","periods":["2025-01"]}`,
			"required field 'scheme' is missing", true},
		{"invalid schema enum", "procurement_party",
			`{"dataset":"secret-marker","scheme":"ID_PLATAFORMA","identifier":"fixture","periods":["2025-01"]}`,
			"placsp_minor", true},
		{"abbreviated hash", "procurement_evidence",
			`{"dataset":"placsp_minor","source_id":"fixture","version_sha256":"secret-marker"}`,
			"64-character lowercase hexadecimal hash", true},
		{"corrected periods", "procurement_party",
			`{"dataset":"placsp_minor","scheme":"ID_PLATAFORMA","identifier":"fixture","periods":["2025-01"]}`,
			"database is not configured", false},
		{"internal failure", "internal_failure", `{}`,
			"Check server logs", false},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			raw := toolsetRPC(t, s, `{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"`+tc.tool+`","arguments":`+tc.args+`}}`)
			var response struct {
				Result *struct {
					IsError bool `json:"isError"`
					Content []struct {
						Text string `json:"text"`
					} `json:"content"`
					Structured *struct {
						Error struct {
							Code        string `json:"code"`
							Message     string `json:"message"`
							Recoverable bool   `json:"recoverable"`
						} `json:"error"`
					} `json:"structuredContent"`
				} `json:"result"`
			}
			if err := json.Unmarshal(raw, &response); err != nil || response.Result == nil {
				t.Fatalf("invalid tools/call response: %s (%v)", raw, err)
			}
			result := response.Result
			if !result.IsError || len(result.Content) != 1 || !strings.Contains(result.Content[0].Text, tc.guidance) {
				t.Fatalf("missing client guidance: %s", raw)
			}
			if strings.Contains(string(raw), "secret-marker") {
				t.Fatalf("response leaked a supplied value: %s", raw)
			}
			if tc.recoverable {
				if result.Structured == nil || result.Structured.Error.Code != "INVALID_ARGUMENTS" ||
					!result.Structured.Error.Recoverable || !strings.Contains(result.Structured.Error.Message, tc.guidance) {
					t.Fatalf("missing structured argument error: %s", raw)
				}
			} else if result.Structured != nil {
				t.Fatalf("non-validation failure was marked recoverable: %s", raw)
			}
		})
	}
}
