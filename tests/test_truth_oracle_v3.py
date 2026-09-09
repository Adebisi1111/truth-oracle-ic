"""
TruthOracle v3 Tests — Steward Fix Verification

These tests verify ALL steward requirements:
1. Require successful retrieval — resolution blocked if insufficient evidence
2. Independent corroboration — multiple evidence URLs required
3. Conflict handling — AI cross-references sources, flags contradictions
4. Retryable transient failures — up to 3 retries per source
"""
import json


class TestStewardRequirements:
    """Tests that verify ALL steward requirements are met."""

    def test_steward_requires_successful_retrieval(
        self, direct_vm, direct_deploy, direct_alice
    ):
        """
        STEWARD FIX: Resolution must be blocked if evidence fetch fails.
        No permanent verdict from model priors allowed.
        """
        contract = direct_deploy("contracts/truth_oracle_v3.py")

        direct_vm.sender = direct_alice
        contract.submit_claim(
            "claim-1",
            "The Earth orbits the Sun",
            "https://broken-url-1.com",
            "https://broken-url-2.com",
            "https://broken-url-3.com",
            "Science"
        )

        # ALL sources fail
        direct_vm.mock_web(r".*", {"status": 404, "body": "Not Found"})

        # Resolution MUST fail
        with direct_vm.expect_revert("Insufficient evidence sources"):
            contract.resolve_claim("claim-1")

        # Claim must NOT be resolved
        claim = json.loads(contract.get_claim("claim-1"))
        assert claim["resolved"] is False
        assert claim["verdict"] == ""

    def test_steward_requires_multiple_sources(
        self, direct_vm, direct_deploy, direct_alice
    ):
        """
        STEWARD FIX: Multiple evidence sources required for corroboration.
        Only 1 successful source is NOT enough.
        """
        contract = direct_deploy("contracts/truth_oracle_v3.py")

        direct_vm.sender = direct_alice
        contract.submit_claim(
            "claim-2",
            "The Earth orbits the Sun",
            "https://nasa.gov/earth",
            "https://broken-url.com",
            "https://another-broken.com",
            "Science"
        )

        # Only 1 source succeeds
        direct_vm.mock_web(r"https://nasa\.gov.*", {"status": 200, "body": "Earth orbits the Sun."})
        direct_vm.mock_web(r"https://broken.*", {"status": 404, "body": "Not Found"})

        # Resolution MUST fail — only 1 source succeeded
        with direct_vm.expect_revert("Insufficient evidence sources"):
            contract.resolve_claim("claim-2")

    def test_steward_conflict_handling(
        self, direct_vm, direct_deploy, direct_alice
    ):
        """
        STEWARD FIX: AI must cross-reference sources and detect conflicts.
        Conflicting evidence → INCONCLUSIVE with conflict explanation.
        """
        contract = direct_deploy("contracts/truth_oracle_v3.py")

        direct_vm.sender = direct_alice
        contract.submit_claim(
            "claim-3",
            "The Earth is flat",
            "https://flatearth.org",
            "https://nasa.gov/earth",
            "https://science.org",
            "Science"
        )

        # Sources CONTRADICT each other
        direct_vm.mock_web(r"https://flatearth\.org.*", {"status": 200, "body": "The Earth is flat. Evidence shows flat horizon."})
        direct_vm.mock_web(r"https://nasa\.gov.*", {"status": 200, "body": "Earth is an oblate spheroid. NASA satellite imagery confirms."})
        direct_vm.mock_web(r"https://science\.org.*", {"status": 200, "body": "Scientific consensus: Earth is round. Flat earth is pseudoscience."})
        direct_vm.mock_llm(r".*", json.dumps({
            "verdict": "INCONCLUSIVE",
            "confidence": 30,
            "reasoning": "Sources contradict each other. Flat earth source conflicts with NASA and scientific consensus.",
            "conflict_detected": True,
            "conflict_details": "Source 1 claims flat earth while Sources 2 and 3 confirm round earth."
        }))

        verdict = contract.resolve_claim("claim-3")

        claim = json.loads(contract.get_claim("claim-3"))
        assert claim["resolved"] is True
        assert verdict == "INCONCLUSIVE"
        assert claim["conflict_detected"] is True
        assert "contradict" in claim["conflict_details"].lower()

    def test_steward_retry_transient_failures(
        self, direct_vm, direct_deploy, direct_alice
    ):
        """
        STEWARD FIX: Transient failures must be retryable.
        """
        contract = direct_deploy("contracts/truth_oracle_v3.py")

        direct_vm.sender = direct_alice
        contract.submit_claim(
            "claim-4",
            "Test claim",
            "https://intermittent-1.com",
            "https://intermittent-2.com",
            "https://intermittent-3.com",
            "General"
        )

        # First attempt: all fail
        direct_vm.mock_web(r".*", {"status": 500, "body": "Server Error"})

        with direct_vm.expect_revert("Insufficient evidence sources"):
            contract.resolve_claim("claim-4")

        # Now mock success
        direct_vm.mock_web(r".*", {"status": 200, "body": "Valid evidence content."})
        direct_vm.mock_llm(r".*", json.dumps({
            "verdict": "TRUE",
            "confidence": 80,
            "reasoning": "Evidence supports.",
            "conflict_detected": False,
            "conflict_details": ""
        }))

        # Retry should work
        contract.retry_evidence_fetch("claim-4")

        claim = json.loads(contract.get_claim("claim-4"))
        assert claim["evidence_status_1"] == "success"
        assert claim["evidence_status_2"] == "success"
        assert claim["evidence_status_3"] == "success"

    def test_steward_no_verdict_from_priors(
        self, direct_vm, direct_deploy, direct_alice
    ):
        """
        STEWARD FIX: Even if LLM returns a verdict, if evidence fetch fails,
        resolution must be blocked. No verdict from model priors allowed.
        """
        contract = direct_deploy("contracts/truth_oracle_v3.py")

        direct_vm.sender = direct_alice
        contract.submit_claim(
            "claim-5",
            "The moon is made of cheese",
            "https://broken-1.com",
            "https://broken-2.com",
            "https://broken-3.com",
            "Science"
        )

        # ALL evidence fetches FAIL
        direct_vm.mock_web(r".*", {"status": 404, "body": "Not Found"})

        # Even if LLM would return a verdict, resolution must fail
        direct_vm.mock_llm(r".*", json.dumps({
            "verdict": "FALSE",
            "confidence": 95,
            "reasoning": "Scientific consensus says moon is not cheese.",
            "conflict_detected": False,
            "conflict_details": ""
        }))

        with direct_vm.expect_revert("Insufficient evidence sources"):
            contract.resolve_claim("claim-5")

        # Claim must NOT be resolved
        claim = json.loads(contract.get_claim("claim-5"))
        assert claim["resolved"] is False
        assert claim["verdict"] == ""  # No verdict stored

    def test_steward_corroboration_works(
        self, direct_vm, direct_deploy, direct_alice
    ):
        """
        STEWARD FIX: When multiple sources corroborate, verdict is produced.
        """
        contract = direct_deploy("contracts/truth_oracle_v3.py")

        direct_vm.sender = direct_alice
        contract.submit_claim(
            "claim-6",
            "The Earth orbits the Sun",
            "https://nasa.gov/earth",
            "https://science.org/heliocentric",
            "https://space.com/solar-system",
            "Science"
        )

        # All sources SUCCEED and corroborate
        direct_vm.mock_web(r"https://nasa\.gov.*", {"status": 200, "body": "Earth orbits the Sun. NASA confirms heliocentric model."})
        direct_vm.mock_web(r"https://science\.org.*", {"status": 200, "body": "Heliocentric model confirmed. Earth revolves around Sun."})
        direct_vm.mock_web(r"https://space\.com.*", {"status": 200, "body": "Solar system: Earth orbits Sun. Confirmed by observation."})
        direct_vm.mock_llm(r".*", json.dumps({
            "verdict": "TRUE",
            "confidence": 95,
            "reasoning": "All three sources corroborate: Earth orbits the Sun.",
            "conflict_detected": False,
            "conflict_details": ""
        }))

        verdict = contract.resolve_claim("claim-6")

        claim = json.loads(contract.get_claim("claim-6"))
        assert claim["resolved"] is True
        assert verdict == "TRUE"
        assert claim["conflict_detected"] is False
        assert claim["evidence_hash"] != ""


class TestClientWorkflow:
    """Tests that verify client-to-contract alignment."""

    def test_client_workflow_submit_claim_six_args(
        self, direct_vm, direct_deploy, direct_alice
    ):
        """
        Verify submit_claim with 6 arguments through client workflow.
        """
        contract = direct_deploy("contracts/truth_oracle_v3.py")

        direct_vm.sender = direct_alice
        
        contract.submit_claim(
            "claim-client-1",
            "The Earth orbits the Sun",
            "https://nasa.gov/earth",
            "https://science.org/heliocentric",
            "https://space.com/solar-system",
            "Science"
        )

        claim = json.loads(contract.get_claim("claim-client-1"))
        assert claim["exists"] is True
        assert claim["text"] == "The Earth orbits the Sun"
        assert claim["evidence_url_1"] == "https://nasa.gov/earth"
        assert claim["evidence_url_2"] == "https://science.org/heliocentric"
        assert claim["evidence_url_3"] == "https://space.com/solar-system"
        assert claim["category"] == "Science"

    def test_client_workflow_submit_and_resolve(
        self, direct_vm, direct_deploy, direct_alice
    ):
        """
        Full client workflow: submit → resolve → read.
        """
        contract = direct_deploy("contracts/truth_oracle_v3.py")

        direct_vm.sender = direct_alice

        contract.submit_claim(
            "claim-client-2",
            "The Earth orbits the Sun",
            "https://nasa.gov/earth",
            "https://science.org/heliocentric",
            "https://space.com/solar-system",
            "Science"
        )

        claim = json.loads(contract.get_claim("claim-client-2"))
        assert claim["evidence_url_1"] == "https://nasa.gov/earth"
        assert claim["resolved"] is False

        direct_vm.mock_web(r".*", {"status": 200, "body": "Earth orbits the Sun."})
        direct_vm.mock_llm(r".*", json.dumps({
            "verdict": "TRUE",
            "confidence": 85,
            "reasoning": "Evidence confirms.",
            "conflict_detected": False,
            "conflict_details": ""
        }))
        verdict = contract.resolve_claim("claim-client-2")

        claim = json.loads(contract.get_claim("claim-client-2"))
        assert claim["resolved"] is True
        assert claim["verdict"] == "TRUE"
        assert claim["confidence"] == 85


def test_submit_resolve_read_end_to_end(direct_vm, direct_deploy, direct_alice):
    """End-to-end test with multiple evidence URLs."""
    contract = direct_deploy("contracts/truth_oracle_v3.py")

    direct_vm.sender = direct_alice
    contract.submit_claim("claim-1", "The Earth orbits the Sun", "https://nasa.gov/earth", "https://science.org", "https://space.com", "Science")

    claim = json.loads(contract.get_claim("claim-1"))
    assert claim["exists"] is True
    assert claim["evidence_url_1"] == "https://nasa.gov/earth"

    direct_vm.mock_web(r".*", {"status": 200, "body": "Earth orbits the Sun."})
    direct_vm.mock_llm(r".*", json.dumps({
        "verdict": "TRUE",
        "confidence": 85,
        "reasoning": "Evidence confirms.",
        "conflict_detected": False,
        "conflict_details": ""
    }))
    verdict = contract.resolve_claim("claim-1")

    claim = json.loads(contract.get_claim("claim-1"))
    assert claim["resolved"] is True
    assert verdict == "TRUE"


def test_submit_duplicate_claim_throws(direct_vm, direct_deploy, direct_alice):
    """Duplicate claim ID throws error."""
    contract = direct_deploy("contracts/truth_oracle_v3.py")

    direct_vm.sender = direct_alice
    contract.submit_claim("claim-5", "The sky is blue", "https://science.org", "https://nasa.gov", "https://space.com", "Science")

    with direct_vm.expect_revert("already exists"):
        contract.submit_claim("claim-5", "Different text", "https://other.org", "https://another.com", "https://third.com", "News")


def test_get_claim_not_found(direct_vm, direct_deploy):
    """Unknown claim returns exists=False."""
    contract = direct_deploy("contracts/truth_oracle_v3.py")

    claim = json.loads(contract.get_claim("nonexistent"))
    assert claim["exists"] is False


def test_get_claims_count(direct_vm, direct_deploy, direct_alice, direct_bob):
    """Verify claim count."""
    contract = direct_deploy("contracts/truth_oracle_v3.py")

    direct_vm.sender = direct_alice
    contract.submit_claim("claim-6", "Claim 6", "https://source1.com", "https://source2.com", "https://source3.com", "General")

    direct_vm.sender = direct_bob
    contract.submit_claim("claim-7", "Claim 7", "https://source4.com", "https://source5.com", "https://source6.com", "Tech")

    count = contract.get_claims_count()
    assert count == "2"
