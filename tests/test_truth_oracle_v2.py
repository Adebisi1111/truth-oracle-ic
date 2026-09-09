"""
TruthOracle v2 Tests — Evidence Retrieval Requirements

These tests verify:
1. Resolution is blocked when evidence fetch fails (no verdict from priors)
2. Resolution succeeds when evidence is retrieved
3. Retry logic works for transient failures
4. Evidence hash is stored for verification
"""
import json


class TestEvidenceRequirements:
    """Tests that evidence retrieval is required before resolution."""

    def test_resolve_blocks_on_failed_evidence_fetch(
        self, direct_vm, direct_deploy, direct_alice
    ):
        """
        CRITICAL: Resolution must be blocked if evidence fetch fails.
        Previously, the AI would give a verdict based on model priors
        even when the evidence URL was unreachable.
        """
        contract = direct_deploy("contracts/truth_oracle_v2.py")

        evidence_url = "https://broken-url-404.com/evidence"
        direct_vm.sender = direct_alice
        contract.submit_claim(
            "claim-1",
            "The Earth orbits the Sun",
            evidence_url,
            "Science"
        )

        # Mock web fetch to FAIL (simulating broken URL)
        direct_vm.mock_web(r".*", {"status": 404, "body": "Not Found"})

        # Resolution should FAIL because evidence couldn't be fetched
        with direct_vm.expect_revert("Evidence retrieval failed"):
            contract.resolve_claim("claim-1")

        # Verify claim is NOT resolved
        claim = json.loads(contract.get_claim("claim-1"))
        assert claim["resolved"] is False
        assert claim["evidence_fetch_status"] == "failed"

    def test_resolve_succeeds_with_valid_evidence(
        self, direct_vm, direct_deploy, direct_alice
    ):
        """
        Resolution succeeds when evidence is successfully retrieved.
        """
        contract = direct_deploy("contracts/truth_oracle_v2.py")

        evidence_url = "https://nasa.gov/earth"
        direct_vm.sender = direct_alice
        contract.submit_claim(
            "claim-2",
            "The Earth orbits the Sun",
            evidence_url,
            "Science"
        )

        # Mock web fetch to SUCCEED
        direct_vm.mock_web(r".*", {"status": 200, "body": "Earth orbits the Sun. NASA confirms heliocentric model."})
        direct_vm.mock_llm(r".*", json.dumps({
            "verdict": "TRUE",
            "confidence": 85,
            "reasoning": "NASA evidence confirms heliocentric model."
        }))

        verdict = contract.resolve_claim("claim-2")

        claim = json.loads(contract.get_claim("claim-2"))
        assert claim["resolved"] is True
        assert claim["evidence_fetch_status"] == "success"
        assert claim["evidence_hash"] != ""
        assert verdict == "TRUE"

    def test_retry_evidence_fetch_after_failure(
        self, direct_vm, direct_deploy, direct_alice
    ):
        """
        Test that failed evidence fetch can be retried without resubmitting.
        """
        contract = direct_deploy("contracts/truth_oracle_v2.py")

        evidence_url = "https://intermittent.com/evidence"
        direct_vm.sender = direct_alice
        contract.submit_claim(
            "claim-3",
            "Test claim",
            evidence_url,
            "General"
        )

        # First attempt fails
        direct_vm.mock_web(r".*", {"status": 500, "body": "Server Error"})
        with direct_vm.expect_revert("Evidence retrieval failed"):
            contract.resolve_claim("claim-3")

        claim = json.loads(contract.get_claim("claim-3"))
        assert claim["evidence_fetch_status"] == "failed"

        # Now mock success and retry
        direct_vm.mock_web(r".*", {"status": 200, "body": "Valid evidence content here."})
        direct_vm.mock_llm(r".*", json.dumps({
            "verdict": "TRUE",
            "confidence": 80,
            "reasoning": "Evidence supports claim."
        }))
        contract.retry_evidence_fetch("claim-3")

        claim = json.loads(contract.get_claim("claim-3"))
        assert claim["evidence_fetch_status"] == "success"

    def test_evidence_hash_stored_for_verification(
        self, direct_vm, direct_deploy, direct_alice
    ):
        """
        Test that evidence hash is stored for verification.
        """
        contract = direct_deploy("contracts/truth_oracle_v2.py")

        evidence_url = "https://example.com/evidence"
        direct_vm.sender = direct_alice
        contract.submit_claim(
            "claim-4",
            "Test claim",
            evidence_url,
            "General"
        )

        direct_vm.mock_web(r".*", {"status": 200, "body": "Evidence content for hashing."})
        direct_vm.mock_llm(r".*", json.dumps({
            "verdict": "TRUE",
            "confidence": 80,
            "reasoning": "Evidence supports."
        }))
        contract.resolve_claim("claim-4")

        claim = json.loads(contract.get_claim("claim-4"))
        assert claim["evidence_hash"] != ""
        assert claim["evidence_hash"].startswith("0x")

    def test_no_verdict_from_model_priors(
        self, direct_vm, direct_deploy, direct_alice
    ):
        """
        CRITICAL TEST: Even if LLM returns a verdict, if evidence fetch fails,
        resolution must be blocked. No verdict from model priors allowed.
        """
        contract = direct_deploy("contracts/truth_oracle_v2.py")

        evidence_url = "https://broken.com/evidence"
        direct_vm.sender = direct_alice
        contract.submit_claim(
            "claim-5",
            "The moon is made of cheese",
            evidence_url,
            "Science"
        )

        # Evidence fetch FAILS
        direct_vm.mock_web(r".*", {"status": 404, "body": "Not Found"})

        # Even if LLM would return a verdict, resolution must fail
        direct_vm.mock_llm(r".*", json.dumps({
            "verdict": "FALSE",
            "confidence": 95,
            "reasoning": "Scientific consensus says moon is not cheese."
        }))

        with direct_vm.expect_revert("Evidence retrieval failed"):
            contract.resolve_claim("claim-5")

        # Claim must NOT be resolved
        claim = json.loads(contract.get_claim("claim-5"))
        assert claim["resolved"] is False
        assert claim["verdict"] == ""  # No verdict stored


class TestClientWorkflow:
    """Tests that verify client-to-contract alignment."""

    def test_client_workflow_submit_claim_four_args(
        self, direct_vm, direct_deploy, direct_alice
    ):
        """
        Verify submit_claim with 4 arguments through client workflow.
        """
        contract = direct_deploy("contracts/truth_oracle_v2.py")

        evidence_url = "https://nasa.gov/earth"
        direct_vm.sender = direct_alice
        
        contract.submit_claim(
            "claim-client-1",
            "The Earth orbits the Sun",
            evidence_url,
            "Science"
        )

        claim = json.loads(contract.get_claim("claim-client-1"))
        assert claim["exists"] is True
        assert claim["text"] == "The Earth orbits the Sun"
        assert claim["evidence_url"] == evidence_url
        assert claim["category"] == "Science"

    def test_client_workflow_submit_and_resolve(
        self, direct_vm, direct_deploy, direct_alice
    ):
        """
        Full client workflow: submit → resolve → read.
        """
        contract = direct_deploy("contracts/truth_oracle_v2.py")

        evidence_url = "https://nasa.gov/earth"
        direct_vm.sender = direct_alice

        contract.submit_claim(
            "claim-client-2",
            "The Earth orbits the Sun",
            evidence_url,
            "Science"
        )

        claim = json.loads(contract.get_claim("claim-client-2"))
        assert claim["evidence_url"] == evidence_url
        assert claim["resolved"] is False

        direct_vm.mock_web(r".*", {"status": 200, "body": "Earth orbits the Sun. NASA confirms."})
        direct_vm.mock_llm(r".*", json.dumps({
            "verdict": "TRUE",
            "confidence": 85,
            "reasoning": "NASA evidence confirms."
        }))
        verdict = contract.resolve_claim("claim-client-2")

        claim = json.loads(contract.get_claim("claim-client-2"))
        assert claim["resolved"] is True
        assert claim["verdict"] == "TRUE"
        assert claim["confidence"] == 85


def test_submit_resolve_read_end_to_end(direct_vm, direct_deploy, direct_alice):
    """End-to-end test with evidence URL."""
    contract = direct_deploy("contracts/truth_oracle_v2.py")

    evidence_url = "https://nasa.gov/earth"
    direct_vm.sender = direct_alice
    contract.submit_claim("claim-1", "The Earth orbits the Sun", evidence_url, "Science")

    claim = json.loads(contract.get_claim("claim-1"))
    assert claim["exists"] is True
    assert claim["evidence_url"] == evidence_url

    direct_vm.mock_web(r".*", {"status": 200, "body": "Earth orbits the Sun."})
    direct_vm.mock_llm(r".*", json.dumps({
        "verdict": "TRUE",
        "confidence": 85,
        "reasoning": "Evidence confirms."
    }))
    verdict = contract.resolve_claim("claim-1")

    claim = json.loads(contract.get_claim("claim-1"))
    assert claim["resolved"] is True
    assert verdict == "TRUE"


def test_submit_duplicate_claim_throws(direct_vm, direct_deploy, direct_alice):
    """Duplicate claim ID throws error."""
    contract = direct_deploy("contracts/truth_oracle_v2.py")

    direct_vm.sender = direct_alice
    contract.submit_claim("claim-5", "The sky is blue", "https://science.org", "Science")

    with direct_vm.expect_revert("already exists"):
        contract.submit_claim("claim-5", "Different text", "https://other.org", "News")


def test_get_claim_not_found(direct_vm, direct_deploy):
    """Unknown claim returns exists=False."""
    contract = direct_deploy("contracts/truth_oracle_v2.py")

    claim = json.loads(contract.get_claim("nonexistent"))
    assert claim["exists"] is False


def test_get_claims_count(direct_vm, direct_deploy, direct_alice, direct_bob):
    """Verify claim count."""
    contract = direct_deploy("contracts/truth_oracle_v2.py")

    direct_vm.sender = direct_alice
    contract.submit_claim("claim-6", "Claim 6", "https://source1.com", "General")

    direct_vm.sender = direct_bob
    contract.submit_claim("claim-7", "Claim 7", "https://source2.com", "Tech")

    count = contract.get_claims_count()
    assert count == "2"
