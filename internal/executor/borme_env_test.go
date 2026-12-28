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

func TestAdsCredentialScope(t *testing.T) {
	t.Setenv("ADS_WRITE_DSN", "writer")
	t.Setenv("ADS_READ_DSN", "reader")
	t.Setenv("PROCUREMENT_READ_DATABASE_URL", "unrelated")
	for _, name := range []string{"institutional_ads", "procurement_search", "echo"} {
		env := buildEnvironment(nil, name)
		if slices.Contains(env, "ADS_WRITE_DSN=writer") || slices.Contains(env, "ADS_READ_DSN=reader") != (name == "institutional_ads") || (name == "institutional_ads" && slices.Contains(env, "PROCUREMENT_READ_DATABASE_URL=unrelated")) {
			t.Fatal("unexpected advertising credentials")
		}
	}
}

func TestExplicitAdvertisingReview(t *testing.T) {
	t.Setenv("ADS_REVIEW_FILE", "/private/review")
	t.Setenv("ADS_READ_DSN", "reader")
	t.Setenv("ADS_WRITE_DSN", "writer")
	for _, sets := range []string{"procurement-research", "procurement-research,advertising-research"} {
		t.Setenv("MCP_TOOLSET", sets)
		for _, name := range []string{"institutional_ads", "procurement_company_dossier", "bdns_search", "borme_search", "echo"} {
			env := buildEnvironment(nil, name)
			ok := name == "institutional_ads" || (name == "procurement_company_dossier" && sets != "procurement-research")
			if slices.Contains(env, "ADS_READ_DSN=reader") != ok || slices.Contains(env, "ADS_REVIEW_FILE=/private/review") != ok || slices.Contains(env, "ADS_WRITE_DSN=writer") {
				t.Fatal("review scope", sets, name)
			}
		}
	}
}

func TestUTEReviewScope(t *testing.T) {
	t.Setenv("EXECUTION_REVIEW_FILE", "archive")
	t.Setenv("PSCP_REVIEW_SHA256", "digest")
	t.Setenv("REGISTER_REVIEW_FILE", "local")
	t.Setenv("REGISTER_REVIEW_SHA256", "hash")
	t.Setenv("UTE_REVIEW_FILE", "file")
	t.Setenv("UTE_REVIEW_SHA256", "pin")
	for _, name := range []string{"procurement_contract", "procurement_search", "procurement_company_dossier", "echo"} {
		env := buildEnvironment(nil, name)
		allowed := name == "procurement_contract"
		if slices.Contains(env, "EXECUTION_REVIEW_FILE=archive") != allowed ||
			slices.Contains(env, "PSCP_REVIEW_SHA256=digest") != allowed ||
			slices.Contains(env, "REGISTER_REVIEW_FILE=local") != allowed || slices.Contains(env, "REGISTER_REVIEW_SHA256=hash") != allowed ||
			slices.Contains(env, "UTE_REVIEW_FILE=file") != allowed || slices.Contains(env, "UTE_REVIEW_SHA256=pin") != allowed {
			t.Fatal("review scope", name)
		}
	}
}

func TestBidderReviewScope(t *testing.T) {
	t.Setenv("BIDDER_REVIEW_FILE", "fixture")
	for _, name := range []string{"procurement_concentration", "procurement_contract", "procurement_company_dossier"} {
		env := buildEnvironment(map[string]string{"BIDDER_REVIEW_SHA256": "hash"}, name)
		want := name == "procurement_concentration"
		if slices.Contains(env, "BIDDER_REVIEW_FILE=fixture") != want || slices.Contains(env, "BIDDER_REVIEW_SHA256=hash") != want {
			t.Errorf("incorrect review environment for %s", name)
		}
	}
}

func TestExecutionIndexScope(t *testing.T) {
	t.Setenv("EXECUTION_INDEX_FILE", "snapshot")
	for _, name := range []string{"procurement_search", "procurement_contract", "procurement_party", "echo"} {
		env := buildEnvironment(map[string]string{"EXECUTION_INDEX_SHA256": "pin"}, name)
		want := name == "procurement_contract" || name == "procurement_search"
		if slices.Contains(env, "EXECUTION_INDEX_FILE=snapshot") != want || slices.Contains(env, "EXECUTION_INDEX_SHA256=pin") != want {
			t.Fatal("index scope", name)
		}
	}
}

func TestGroupReviewScope(t *testing.T) {
	t.Setenv("GROUP_REVIEW_FILE", "fixture")
	for _, name := range []string{"procurement_company_dossier", "procurement_contract", "borme_search"} {
		env := buildEnvironment(map[string]string{"GROUP_REVIEW_SHA256": "digest"}, name)
		allowed := name == "procurement_company_dossier"
		if slices.Contains(env, "GROUP_REVIEW_FILE=fixture") != allowed || slices.Contains(env, "GROUP_REVIEW_SHA256=digest") != allowed {
			t.Errorf("incorrect group environment for %s", name)
		}
	}
}

func TestCatalanRegisterScope(t *testing.T) {
	t.Setenv("RPC_CAT_REVIEW_FILE", "fixture")
	for _, name := range []string{"procurement_contract", "procurement_company_dossier", "procurement_search"} {
		env := buildEnvironment(map[string]string{"RPC_CAT_REVIEW_SHA256": "digest"}, name)
		allowed := name == "procurement_contract"
		if slices.Contains(env, "RPC_CAT_REVIEW_FILE=fixture") != allowed || slices.Contains(env, "RPC_CAT_REVIEW_SHA256=digest") != allowed {
			t.Errorf("incorrect RPC environment for %s", name)
		}
	}
}

func TestLocalAccountContrastScope(t *testing.T) {
	for _, sets := range []string{"procurement-research", "local-accounts", "procurement-research,local-accounts"} {
		t.Setenv("MCP_TOOLSET", sets)
		for _, name := range []string{"procurement_party", "procurement_search", "local_accounts"} {
			env := buildEnvironment(map[string]string{"LOCAL_ACCOUNTS_ARCHIVE": "accounts", "BDGEL_ARCHIVE": "registry"}, name)
			want := name == "local_accounts" || (name == "procurement_party" && sets == "procurement-research,local-accounts")
			if slices.Contains(env, "LOCAL_ACCOUNTS_ARCHIVE=accounts") != want || slices.Contains(env, "BDGEL_ARCHIVE=registry") != want {
				t.Fatalf("unexpected access for %s in %s", name, sets)
			}
		}
	}
}
