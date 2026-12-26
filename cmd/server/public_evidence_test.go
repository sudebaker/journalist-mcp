package main

import (
	"encoding/json"
	"testing"
	"time"

	"github.com/mark3labs/mcp-go/server"
	"github.com/sudebaker/journalist-mcp/internal/config"
	"github.com/sudebaker/journalist-mcp/internal/executor"
)

func TestPublicEvidenceEnvelopesArePreserved(t *testing.T) {
	cfg := &config.Config{}
	cfg.Execution.WorkingDir = t.TempDir()
	cfg.Execution.DefaultTimeout = 5 * time.Second
	cfg.Execution.MaxConcurrency = 1

	const fixture = `{"success":true,"request_id":"fixture","content":[{"type":"text","text":"readable evidence"}],"structured_content":{"results":[{"id":"fixture-ref","url":"https://example.invalid/fixture"}]}}`
	for _, name := range []string{"bdns_search", "borme_search", "institutional_ads"} {
		cfg.Tools = append(cfg.Tools, config.ToolConfig{
			Name: name, Command: "/bin/sh", Args: []string{"-c", "printf '%s' '" + fixture + "'"},
		})
	}
	runner := executor.New(cfg)
	defer runner.Close()
	s := server.NewMCPServer("test", "test", server.WithToolCapabilities(true))
	for _, tool := range cfg.Tools {
		registerTool(s, runner, tool)
		raw := toolsetRPC(t, s, `{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"`+tool.Name+`","arguments":{}}}`)
		var response struct {
			Result *struct {
				Content []struct {
					Text string `json:"text"`
				} `json:"content"`
				Structured struct {
					Results []struct {
						ID  string `json:"id"`
						URL string `json:"url"`
					} `json:"results"`
				} `json:"structuredContent"`
			} `json:"result"`
		}
		if err := json.Unmarshal(raw, &response); err != nil || response.Result == nil {
			t.Fatalf("invalid response: %s (%v)", raw, err)
		}
		r := response.Result
		if len(r.Content) != 1 || r.Content[0].Text != "readable evidence" ||
			len(r.Structured.Results) != 1 || r.Structured.Results[0].ID != "fixture-ref" ||
			r.Structured.Results[0].URL != "https://example.invalid/fixture" {
			t.Fatalf("evidence envelope not preserved for %s: %s", tool.Name, raw)
		}
	}
}
