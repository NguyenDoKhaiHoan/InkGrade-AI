"""Append-only local review for a digest-bound CV release result."""
from copy import deepcopy
from datetime import datetime, timezone

from .cv_release import FREE_MCQ, MCQ, digest, verify_result


class ReviewLedger:
    def __init__(self, prediction):
        self._prediction = deepcopy(verify_result(prediction))
        self.prediction_sha256 = digest(self._prediction)
        self._revisions = []

    def revise(self, *, actor, prediction_sha256, expected_revision, request_id, corrections, scope="local_demo"):
        if (not isinstance(actor, str) or not actor.strip() or not isinstance(request_id, str) or not request_id.strip() or
                prediction_sha256 != self.prediction_sha256 or not corrections or scope not in {"local_demo", "backend_authenticated"}):
            raise ValueError("Review requires identity, source digest and explicit decisions")
        replay_key = digest({"actor": actor, "scope": scope, "decisions": corrections})
        prior = next((row for row in self._revisions if row["request_id"] == request_id), None)
        if prior:
            if prior["request_sha256"] != replay_key:
                raise ValueError("Conflicting review request ID")
            return deepcopy(prior)
        if type(expected_revision) is not int or expected_revision != len(self._revisions):
            raise ValueError("Stale review revision")
        candidates = {q["candidate_id"]: q for page in self._prediction["pages"] for q in page["questions"]}
        pages = {page["page_id"] for page in self._prediction["pages"]}
        detected_ids = {q["question_id"] for q in candidates.values() if q["question_id"] is not None}
        seen, decisions = set(), []
        for correction in corrections:
            cid, action = correction.get("candidate_id"), correction["disposition"]
            manual_page = correction.get("manual_page_id")
            if cid is None and manual_page in pages and self._prediction["document_type"] in {MCQ, FREE_MCQ}:
                if correction.get("question_id") in detected_ids:
                    raise ValueError("Review the existing candidate for this question ID")
                cid = f"{manual_page}:manual:{digest(correction.get('question_id'))}"
                item = {"question_type": "multiple_choice", "resolved_prediction": {"canceled_options": [], "selected_options": []}}
                if action != "verified":
                    raise ValueError("A manually added question needs explicit verification")
            else:
                item = candidates.get(cid)
                manual_page = None
            if item is None or cid in seen or action not in {"verified", "needs_review", "rejected"}:
                raise ValueError("Invalid or duplicate review candidate")
            seen.add(cid)
            row = {"candidate_id": cid, "disposition": action, "note": correction.get("note", "")}
            if manual_page:
                row.update(source="teacher_added_missing_question", page_id=manual_page)
            if action == "verified":
                target = correction.get("question_id")
                state, value = correction.get("answer_state"), correction.get("answer")
                if not isinstance(target, str) or not target.strip() or target != target.strip():
                    raise ValueError("A verified answer requires the canonical question ID")
                if state == "blank":
                    if value is not None or correction.get("blank_confirmed") is not True:
                        raise ValueError("Blank requires explicit visual confirmation")
                    model = item["resolved_prediction"]
                    if model["canceled_options"] and not model["selected_options"]:
                        raise ValueError("All-canceled questions await the business rule")
                elif (state != "answered" or not isinstance(value, str) or not value.strip() or
                      (item["question_type"] == "multiple_choice" and value not in {"A", "B", "C", "D"})):
                    raise ValueError("Resolve uncertain or multiple selections before verification")
                row.update(question_id=target, answer_state=state, answer=value)
            decisions.append(row)
        latest = {row["candidate_id"]: row for rev in self._revisions for row in rev["decisions"]}
        latest.update({row["candidate_id"]: row for row in decisions})
        targets = [row["question_id"] for row in latest.values() if row["disposition"] == "verified"]
        if len(targets) != len(set(targets)):
            raise ValueError("Multiple verified answers for one canonical question")
        revision = {"revision": len(self._revisions)+1, "request_id": request_id, "request_sha256": replay_key,
                    "reviewer_id": actor, "verification_scope": scope,
                    "created_at_utc": datetime.now(timezone.utc).isoformat(), "decisions": decisions}
        self._revisions.append(revision)
        return deepcopy(revision)

    def export(self):
        latest = {row["candidate_id"]: {**row, "reviewer_id": rev["reviewer_id"], "revision": rev["revision"],
                                        "verification_scope": rev["verification_scope"]}
                  for rev in self._revisions for row in rev["decisions"]}
        predicted_ids = {row["candidate_id"] for page in self._prediction["pages"] for row in page["questions"]}
        return deepcopy({"schema_version": "inkgrade.cv.review.1", "content_trust": "untrusted_text_data",
                         "prediction_sha256": self.prediction_sha256, "original_prediction": self._prediction,
                         "review_revisions": self._revisions,
                         "verified_answers": [row for row in latest.values() if row["disposition"] == "verified"],
                         "review_complete": not self._prediction["processing_errors"] and not any(
                             page["processing_errors"] for page in self._prediction["pages"]) and bool(predicted_ids) and
                             predicted_ids <= latest.keys() and all(latest[key]["disposition"] in {"verified", "rejected"}
                                                                   for key in predicted_ids),
                         "grading_eligible": False, "grading_candidates": []})
