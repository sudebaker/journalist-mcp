package executor

import (
	"slices"
	"testing"
)

func TestBormeCredentialScope(t *testing.T) {
	t.Setenv("BORME_WRITE_DSN", "fixture-write")
	t.Setenv("BORME_READ_DSN", "fixture-read")
	for _, name := range []string{"borme_search", "procurement_company_dossier", "bdns_search"} {
		env := buildEnvironment(map[string]string{"BORME_ARCHIVE": "fixture-archive"}, name)
		allowed := name != "bdns_search"
		if slices.Contains(env, "BORME_WRITE_DSN=fixture-write") || slices.Contains(env, "BORME_READ_DSN=fixture-read") != allowed || slices.Contains(env, "BORME_ARCHIVE=fixture-archive") != allowed {
			t.Errorf("incorrect BORME environment for %s", name)
		}
	}
}
