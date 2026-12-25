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

func TestBDNSCredentialScope(t *testing.T) {
	t.Setenv("BDNS_WRITE_DSN", "fixture-write")
	t.Setenv("BDNS_READ_DSN", "fixture-read")
	for _, name := range []string{"bdns_search", "procurement_company_dossier", "procurement_company_discovery", "borme_search", "procurement_supplier_profile"} {
		env := buildEnvironment(nil, name)
		if slices.Contains(env, "BDNS_WRITE_DSN=fixture-write") || slices.Contains(env, "BDNS_READ_DSN=fixture-read") != (name == "bdns_search" || name == "procurement_company_dossier" || name == "procurement_company_discovery") {
			t.Errorf("incorrect BDNS environment for %s", name)
		}
	}
}
