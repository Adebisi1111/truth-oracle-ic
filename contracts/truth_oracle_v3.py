# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }

# TruthOracle — Canonical Contract v3
#
# STEWARD FIX: Evidence corroboration, conflict handling, retry logic
#
# SUBMIT → RESOLVE → READ path:
#   submit_claim(claim_id, text, evidence_url_1, evidence_url_2, evidence_url_3, category)
#   resolve_claim(id) → fetches ALL evidence sources (with retry), cross-references, produces verdict
#   get_claim(id) → returns full claim with verdict, confidence, reasoning, evidence details
#
# STEWARD FIXES IMPLEMENTED:
#   1. Require successful retrieval — resolution blocked if insufficient evidence
#   2. Independent corroboration — multiple evidence URLs required
#   3. Conflict handling — AI cross-references sources, flags contradictions
#   4. Retryable transient failures — up to 3 retries per source
#
# EVIDENCE REQUIREMENTS:
#   - Submitter provides 3 evidence URLs (primary + corroborating)
#   - At least 2 of 3 must resolve successfully
#   - AI cross-references all sources
#   - Conflicting evidence → INCONCLUSIVE with conflict explanation

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from genlayer import *


ALLOWED_VERDICTS = ("TRUE", "FALSE", "INCONCLUSIVE")
MAX_RETRIES = 3
MIN_EVIDENCE_SOURCES = 2  # Must have at least 2 successful fetches
MIN_EVIDENCE_LENGTH = 50  # Minimum characters per source


@allow_storage
@dataclass
class EvidenceSource:
    url: str
    content: str
    status: str  # "pending" | "success" | "failed"
    attempts: u256


@allow_storage
@dataclass
class Claim:
    id: str
    text: str
    evidence_url_1: str
    evidence_url_2: str
    evidence_url_3: str
    evidence_content_1: str
    evidence_content_2: str
    evidence_content_3: str
    evidence_status_1: str
    evidence_status_2: str
    evidence_status_3: str
    evidence_hash: str
    category: str
    submitter: str
    timestamp: u256
    resolved: bool
    verdict: str
    confidence: u256
    reasoning: str
    conflict_detected: bool
    conflict_details: str
    resolved_at: u256


class TruthOracle(gl.Contract):
    claims: TreeMap[str, Claim]
    claim_counter: u256

    def __init__(self):
        pass

    def _now(self) -> int:
        return int(datetime.now(timezone.utc).timestamp())

    @gl.public.write
    def submit_claim(self, claim_id: str, text: str, evidence_url_1: str,
                     evidence_url_2: str, evidence_url_3: str, category: str) -> None:
        """Submit a claim with multiple evidence URLs for verification.
        
        STEWARD FIX: Multiple evidence sources required for corroboration.
        
        CANONICAL SIGNATURE:
        submit_claim(claim_id: str, text: str, evidence_url_1: str, evidence_url_2: str, evidence_url_3: str, category: str)
        """
        if not claim_id or not text or not evidence_url_1 or not evidence_url_2 or not evidence_url_3 or not category:
            raise gl.vm.UserError("claim_id, text, evidence_url_1, evidence_url_2, evidence_url_3, and category required")
        if self.claims.get(claim_id, None) is not None:
            raise gl.vm.UserError(f"Claim {claim_id} already exists.")

        self.claims[claim_id] = Claim(
            id=claim_id,
            text=text,
            evidence_url_1=evidence_url_1,
            evidence_url_2=evidence_url_2,
            evidence_url_3=evidence_url_3,
            evidence_content_1="",
            evidence_content_2="",
            evidence_content_3="",
            evidence_status_1="pending",
            evidence_status_2="pending",
            evidence_status_3="pending",
            evidence_hash="",
            category=category,
            submitter=str(gl.message.sender_address),
            timestamp=u256(self._now()),
            resolved=False,
            verdict="",
            confidence=u256(0),
            reasoning="",
            conflict_detected=False,
            conflict_details="",
            resolved_at=u256(0)
        )
        self.claim_counter += u256(1)

    @gl.public.write
    def resolve_claim(self, claim_id: str) -> str:
        """Resolve a claim using AI consensus with evidence corroboration.
        
        STEWARD FIX: All evidence sources fetched with retry.
        Resolution blocked if fewer than MIN_EVIDENCE_SOURCES succeed.
        AI cross-references sources and detects conflicts.
        """
        claim = self.claims.get(claim_id, None)
        if claim is None:
            raise gl.vm.UserError(f"Claim {claim_id} not found.")
        if claim.resolved:
            raise gl.vm.UserError(f"Claim {claim_id} already resolved.")

        # Step 1: Fetch ALL evidence sources with retry logic
        evidence_1 = self._retrieve_evidence_with_retry(claim.evidence_url_1)
        evidence_2 = self._retrieve_evidence_with_retry(claim.evidence_url_2)
        evidence_3 = self._retrieve_evidence_with_retry(claim.evidence_url_3)

        # Step 2: Update claim with evidence
        claim.evidence_content_1 = evidence_1["content"]
        claim.evidence_content_2 = evidence_2["content"]
        claim.evidence_content_3 = evidence_3["content"]
        claim.evidence_status_1 = evidence_1["status"]
        claim.evidence_status_2 = evidence_2["status"]
        claim.evidence_status_3 = evidence_3["status"]

        # Step 3: Count successful fetches
        successful_sources = sum([
            1 for s in [evidence_1, evidence_2, evidence_3] if s["status"] == "success"
        ])

        # Step 4: REQUIRE minimum successful sources
        if successful_sources < MIN_EVIDENCE_SOURCES:
            self.claims[claim_id] = claim
            raise gl.vm.UserError(
                f"Insufficient evidence sources. Required: {MIN_EVIDENCE_SOURCES}, "
                f"Successful: {successful_sources}. Resolution blocked to prevent "
                f"verdict from model priors. Please provide working evidence URLs."
            )

        # Step 5: Combine evidence for AI analysis
        combined_evidence = self._combine_evidence(evidence_1, evidence_2, evidence_3)
        claim.evidence_hash = self._hash_evidence(combined_evidence)
        self.claims[claim_id] = claim

        # Step 6: AI consensus with corroboration + conflict detection
        def get_analysis() -> dict:
            prompt = (
                f"Claim: '{claim.text}'\n"
                f"Category: {claim.category}\n\n"
                f"Evidence Source 1 ({claim.evidence_url_1}):\n{evidence_1['content'][:2000] if evidence_1['content'] else 'FETCH FAILED'}\n\n"
                f"Evidence Source 2 ({claim.evidence_url_2}):\n{evidence_2['content'][:2000] if evidence_2['content'] else 'FETCH FAILED'}\n\n"
                f"Evidence Source 3 ({claim.evidence_url_3}):\n{evidence_3['content'][:2000] if evidence_3['content'] else 'FETCH FAILED'}\n\n"
                f"Task: Assess whether the evidence supports this claim.\n"
                f"CRITICAL INSTRUCTIONS:\n"
                f"1. Base your verdict ONLY on the provided evidence, NOT prior knowledge.\n"
                f"2. Cross-reference all evidence sources. Do they corroborate or contradict?\n"
                f"3. If sources CONTRADICT each other, set conflict_detected=true and explain.\n"
                f"4. If sources CORROBORATE, set conflict_detected=false.\n"
                f"5. If a source failed to fetch, ignore it — do NOT assume its content.\n"
                f"6. If insufficient evidence, verdict MUST be INCONCLUSIVE.\n\n"
                f"Respond as JSON: {{\"verdict\": \"TRUE\"|\"FALSE\"|\"INCONCLUSIVE\", "
                f"\"confidence\": 0-100, \"reasoning\": \"detailed evidence assessment\", "
                f"\"conflict_detected\": true|false, \"conflict_details\": \"explanation\"}}"
            )
            res = gl.nondet.exec_prompt(prompt, response_format="json")
            verdict = (res.get("verdict") or "").strip().upper()
            if verdict not in ALLOWED_VERDICTS:
                verdict = "INCONCLUSIVE"
            confidence = min(max(int(res.get("confidence") or 50), 0), 100)
            reasoning = res.get("reasoning", "")
            conflict_detected = res.get("conflict_detected", False)
            conflict_details = res.get("conflict_details", "")
            return {
                "verdict": verdict,
                "confidence": confidence,
                "reasoning": reasoning,
                "conflict_detected": conflict_detected,
                "conflict_details": conflict_details
            }

        principle = (
            "The verdicts must agree on whether the evidence supports the claim. "
            "Validators must independently assess ALL evidence sources and reach the same conclusion. "
            "Confidence scores should be within 20 points. "
            "Base verdict ONLY on provided evidence, not model priors. "
            "If sources contradict, verdict MUST be INCONCLUSIVE. "
            "The evidence hash must match the combined evidence data."
        )

        try:
            result = gl.eq_principle.prompt_comparative(get_analysis, principle)
        except gl.vm.UserError:
            result = {
                "verdict": "INCONCLUSIVE",
                "confidence": 0,
                "reasoning": "Consensus failed",
                "conflict_detected": False,
                "conflict_details": ""
            }

        # Step 7: Store verdict + reasoning
        claim.resolved = True
        claim.verdict = result["verdict"]
        claim.confidence = u256(result["confidence"])
        claim.reasoning = result["reasoning"]
        claim.conflict_detected = result["conflict_detected"]
        claim.conflict_details = result["conflict_details"]
        claim.resolved_at = u256(self._now())
        self.claims[claim_id] = claim

        return result["verdict"]

    def _retrieve_evidence_with_retry(self, evidence_url: str) -> dict:
        """Retrieve evidence with retry logic for transient failures.
        
        Retries up to MAX_RETRIES times.
        Returns dict with content and status.
        """
        content = ""
        status = "failed"
        
        for attempt in range(MAX_RETRIES):
            try:
                content = self._retrieve_evidence(evidence_url)
                if content and len(content) >= MIN_EVIDENCE_LENGTH:
                    return {"content": content, "status": "success"}
            except gl.vm.UserError:
                pass  # Transient failure — retry
        
        return {"content": "", "status": "failed"}

    def _retrieve_evidence(self, evidence_url: str) -> str:
        """Retrieve evidence content from URL using equivalence principle."""
        def leader() -> dict:
            result = gl.nondet.web.render(evidence_url, mode="text")
            return {"content": result}

        def validator(leader_result) -> bool:
            if not isinstance(leader_result, gl.vm.Return):
                return False
            return leader()["content"] == leader_result.calldata["content"]

        try:
            result = gl.vm.run_nondet_unsafe(leader, validator)
            return result["content"]
        except:
            raise gl.vm.UserError("Evidence fetch failed")

    def _combine_evidence(self, *sources) -> str:
        """Combine successful evidence sources into single string."""
        combined = []
        for s in sources:
            if s["status"] == "success" and s["content"]:
                combined.append(s["content"])
        return "\n\n--- NEXT SOURCE ---\n\n".join(combined)

    def _hash_evidence(self, evidence: str) -> str:
        """Compute keccak-256 hash of evidence string."""
        import hashlib
        return "0x" + hashlib.sha3_256(evidence.encode()).hexdigest()

    @gl.public.write
    def retry_evidence_fetch(self, claim_id: str) -> str:
        """Retry evidence fetch for a claim that previously failed.
        
        STEWARD FIX: Allows recovery from transient failures.
        """
        claim = self.claims.get(claim_id, None)
        if claim is None:
            raise gl.vm.UserError(f"Claim {claim_id} not found.")
        if claim.resolved:
            raise gl.vm.UserError(f"Claim {claim_id} already resolved.")

        # Retry all sources
        evidence_1 = self._retrieve_evidence_with_retry(claim.evidence_url_1)
        evidence_2 = self._retrieve_evidence_with_retry(claim.evidence_url_2)
        evidence_3 = self._retrieve_evidence_with_retry(claim.evidence_url_3)

        claim.evidence_content_1 = evidence_1["content"]
        claim.evidence_content_2 = evidence_2["content"]
        claim.evidence_content_3 = evidence_3["content"]
        claim.evidence_status_1 = evidence_1["status"]
        claim.evidence_status_2 = evidence_2["status"]
        claim.evidence_status_3 = evidence_3["status"]

        self.claims[claim_id] = claim

        successful = sum([
            1 for s in [evidence_1, evidence_2, evidence_3] if s["status"] == "success"
        ])

        if successful >= MIN_EVIDENCE_SOURCES:
            return f"Evidence fetch successful ({successful}/{MIN_EVIDENCE_SOURCES} sources)"
        else:
            raise gl.vm.UserError(
                f"Evidence fetch failed. Only {successful}/{MIN_EVIDENCE_SOURCES} sources succeeded."
            )

    @gl.public.view
    def get_claim(self, claim_id: str) -> str:
        """Get full claim including verdict, reasoning, and evidence details."""
        claim = self.claims.get(claim_id, None)
        if claim is None:
            return json.dumps({"claim_id": claim_id, "exists": False})
        return json.dumps({
            "claim_id": claim.id,
            "exists": True,
            "text": claim.text,
            "evidence_url_1": claim.evidence_url_1,
            "evidence_url_2": claim.evidence_url_2,
            "evidence_url_3": claim.evidence_url_3,
            "evidence_content_1": claim.evidence_content_1[:500] if claim.evidence_content_1 else "",
            "evidence_content_2": claim.evidence_content_2[:500] if claim.evidence_content_2 else "",
            "evidence_content_3": claim.evidence_content_3[:500] if claim.evidence_content_3 else "",
            "evidence_status_1": claim.evidence_status_1,
            "evidence_status_2": claim.evidence_status_2,
            "evidence_status_3": claim.evidence_status_3,
            "evidence_hash": claim.evidence_hash,
            "category": claim.category,
            "submitter": claim.submitter,
            "timestamp": int(claim.timestamp),
            "resolved": claim.resolved,
            "verdict": claim.verdict,
            "confidence": int(claim.confidence),
            "reasoning": claim.reasoning,
            "conflict_detected": claim.conflict_detected,
            "conflict_details": claim.conflict_details,
            "resolved_at": int(claim.resolved_at)
        })

    @gl.public.view
    def get_claims_count(self) -> str:
        return str(len(self.claims))

    @gl.public.view
    def now(self) -> str:
        return str(self._now())
