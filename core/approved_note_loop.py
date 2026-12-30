"""Consume one human-approved canonical store_note per invocation."""

import hashlib
import json
import uuid
from contextlib import closing

import canonical_approval as approvals
import canonical_write as intake
import lequtis as kernel


def run_once():
    with closing(intake._open()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        intake._schema(db)
        row = db.execute(
            """
            SELECT t.id, e.event_id, e.payload
            FROM tasks t
            JOIN agenda a ON a.id=t.agenda_id
            LEFT JOIN events e ON e.event_id=(
                SELECT event_id FROM events
                WHERE event_type='canonical.approved'
                  AND json_extract(payload,'$.task_id')=t.id
                ORDER BY seq DESC LIMIT 1
            )
            WHERE t.status='approved' AND a.status='approved'
              AND a.cancelled_at IS NULL AND t.action='store_note'
            ORDER BY a.priority DESC,t.created,t.id LIMIT 1
            """
        ).fetchone()
        if row is None:
            return {"status": "idle"}
        intake._verify_chain(db)
        if row["event_id"] is None:
            raise ValueError("approval_receipt_missing")

        approval = json.loads(row["payload"])
        ids = intake._ids(approval["principal"], approval["idempotency_key"])
        record = intake._existing(db, ids)
        if record is None:
            raise ValueError("approved_intake_missing")
        if (
            row["event_id"] != approvals._decision_event_id(ids)
            or approval["decision"] != "approved"
            or approval["to_status"] != "approved"
            or approval["from_status"] != "awaiting_approval"
            or approval["scope_key"] != ids["key"]
            or approval["agenda_id"] != ids["agenda_id"]
            or approval["intake_event_id"] != ids["event_id"]
            or approval["intake_event_hash"] != record["event"]["event_hash"]
            or approval["request_hash"] != record["request_hash"]
            or ids["task_id"] != row["id"]
            or record["principal"] != approval["principal"]
            or record["task"]["action"] != "store_note"
        ):
            raise ValueError("approval_receipt_binding_mismatch")

        request = json.loads(record["event"]["payload"])["request"]
        note = request["memory"]
        correlation = row["event_id"]
        memory_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "lequtis:approved-note:" + correlation))
        ts = kernel.now()
        db.execute(
            "INSERT INTO memory(id,kind,content,created,updated) VALUES (?,?,?,?,?)",
            (memory_id, note["kind"], note["content"], ts, ts),
        )
        observed = db.execute("SELECT kind,content FROM memory WHERE id=?", (memory_id,)).fetchone()
        if tuple(observed) != (note["kind"], note["content"]):
            raise ValueError("memory_readback_mismatch")
        digest = hashlib.sha256(observed["content"].encode()).hexdigest()
        receipt = {
            "correlation_id": correlation,
            "task_id": ids["task_id"],
            "agenda_id": ids["agenda_id"],
            "memory_id": memory_id,
            "request_hash": record["request_hash"],
            "content_sha256": digest,
            "approval_channel": approval["channel"],
        }
        db.execute(
            "UPDATE tasks SET status='completed',result=?,updated=? WHERE id=?",
            (intake._json(receipt), ts, ids["task_id"]),
        )
        db.execute("UPDATE agenda SET status='done',updated=? WHERE id=?", (ts, ids["agenda_id"]))
        phases = {
            "NOTICE": {"task_id": ids["task_id"]},
            "THINK": {"action": "store_note"},
            "CHOOSE": {"approval_event_id": correlation},
            "ACT": {"memory_id": memory_id},
            "OBSERVE": {"content_sha256": digest},
            "EVALUATE": {"verdict": "stored_content_matches_approved_content"},
            "LEARN": {"provenance": "human_approved_note"},
            "REMEMBER": {"memory_id": memory_id, "kind": note["kind"]},
            "UPDATE_AGENDA": {"agenda_id": ids["agenda_id"], "status": "done"},
        }
        evidence = {**receipt, "phases": phases}
        db.execute(
            """
            INSERT INTO loop_runs(id,correlation_id,phase,status,task_id,evidence,created,updated)
            VALUES (?,?,'UPDATE_AGENDA','completed',?,?,?,?)
            """,
            (correlation, correlation, ids["task_id"], intake._json(evidence), ts, ts),
        )
        event_hash = kernel._append_event(db, "canonical.note_completed", evidence)
    return {"status": "completed", **receipt, "event_hash": event_hash}


if __name__ == "__main__":
    print(json.dumps(run_once(), sort_keys=True))
