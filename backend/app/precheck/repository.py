"""模板实例预检的持久化仓库：模板版本、草稿、回执、登记与审计。

复用 ``app.store.store`` 的数据库文件（由 ``WORKBENCH_DB`` 决定），
与通用模块记录共处一个 SQLite 库，但表结构按预检证据链设计。
所有写入均在短连接事务中提交，回执一旦落库即不可被业务流程改写。
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from typing import Any

from app.store import store

from .security import sha256_canonical
from .seed_data import SEED_VERSION_V1


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12].upper()}"


def version_content_hash(version: dict[str, Any]) -> str:
    """模板版本「原文内容」哈希：覆盖说明栏、条款正文、占位规则与正文模板。"""
    return sha256_canonical(
        {
            "template_code": version["template_code"],
            "template_name": version["template_name"],
            "version": version["version"],
            "guidance": version.get("guidance", []),
            "clauses": version.get("clauses", []),
            "placeholders": version.get("placeholders", []),
            "body_template": version.get("body_template", ""),
        }
    )


class PrecheckRepository:
    def __init__(self) -> None:
        self.db_path = store.path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_tables()
        self.seed_template_family()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_tables(self) -> None:
        with closing(self.connect()) as db, db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS pc_template_versions (
                    version_id TEXT PRIMARY KEY,
                    template_code TEXT NOT NULL,
                    template_name TEXT NOT NULL,
                    version TEXT NOT NULL,
                    owner TEXT,
                    released_at TEXT,
                    guidance_json TEXT NOT NULL,
                    clauses_json TEXT NOT NULL,
                    placeholders_json TEXT NOT NULL,
                    body_template TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    readable INTEGER NOT NULL DEFAULT 1,
                    correction_note TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pc_content_events (
                    event_id TEXT PRIMARY KEY,
                    version_id TEXT NOT NULL,
                    readable INTEGER NOT NULL,
                    reason TEXT,
                    actor TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pc_drafts (
                    draft_id TEXT PRIMARY KEY,
                    draft_no TEXT,
                    title TEXT NOT NULL,
                    filled_by TEXT,
                    party TEXT,
                    amount TEXT,
                    template_version_id TEXT NOT NULL,
                    values_json TEXT NOT NULL,
                    submitted_body TEXT NOT NULL,
                    body_hash TEXT NOT NULL,
                    status TEXT NOT NULL,
                    last_receipt_id TEXT,
                    hold_reason TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pc_receipts (
                    receipt_id TEXT PRIMARY KEY,
                    report_id TEXT NOT NULL,
                    draft_id TEXT NOT NULL,
                    template_version_id TEXT NOT NULL,
                    template_content_hash TEXT NOT NULL,
                    submitted_body_hash TEXT NOT NULL,
                    verdict TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    report_json TEXT NOT NULL,
                    report_hash TEXT NOT NULL,
                    template_snapshot_json TEXT NOT NULL,
                    seal TEXT NOT NULL,
                    interrupt_simulated INTEGER NOT NULL DEFAULT 0,
                    issued_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pc_registrations (
                    registration_id TEXT PRIMARY KEY,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    draft_id TEXT NOT NULL,
                    receipt_id TEXT NOT NULL,
                    contract_id INTEGER,
                    outcome TEXT NOT NULL,
                    evidence_basis TEXT,
                    evidence_verified INTEGER NOT NULL DEFAULT 0,
                    legal_review_json TEXT,
                    message TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pc_register_attempts (
                    attempt_id TEXT PRIMARY KEY,
                    idempotency_key TEXT,
                    draft_id TEXT,
                    receipt_id TEXT,
                    outcome TEXT NOT NULL,
                    gate TEXT,
                    reason TEXT,
                    evidence_basis TEXT,
                    contract_id INTEGER,
                    request_json TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )

    # ------------------------------------------------------------------ seed
    def seed_template_family(self) -> None:
        """幂等写入旧版 v1.0（说明栏上限 30 天），并在通用模板目录登记一行。"""
        with closing(self.connect()) as db, db:
            exists = db.execute(
                "SELECT 1 FROM pc_template_versions WHERE version_id=?",
                (SEED_VERSION_V1["version_id"],),
            ).fetchone()
            if not exists:
                self._insert_version_row(db, SEED_VERSION_V1, created_at=now_iso())
        self._ensure_catalog_row(SEED_VERSION_V1)

    @staticmethod
    def _ensure_catalog_row(version: dict[str, Any]) -> None:
        """在通用「模板管理」模块中登记模板族目录行（仅展示与关联用）。"""
        with store.edit("template"):
            rows = store.rows("template")
            if any(int(row.get("id", 0)) == 4 for row in rows):
                return
            rows.append(
                {
                    "id": 4,
                    "status": "已确认",
                    "pending": False,
                    "abnormal": False,
                    "模板名称": version["template_name"],
                    "合同类型": "责任限制",
                    "版本号": version["version"],
                    "更新日期": version.get("released_at", "")[:10],
                    "登记编号": "TEMP-PCAP-001",
                    "负责人": version.get("owner", "陈负责人"),
                    "生效版本": version["version"],
                    "备注说明": (
                        "含条款正文责任预检的模板族；说明栏赔偿期限推荐上限 30 天（填写提示），"
                        "正文变量以实际提交为准；预检证据见模板实例风险报告。"
                    ),
                    "_precheck_template_code": version["template_code"],
                    "_precheck_latest_version_id": version["version_id"],
                }
            )

    @staticmethod
    def _version_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "version_id": row["version_id"],
            "template_code": row["template_code"],
            "template_name": row["template_name"],
            "version": row["version"],
            "owner": row["owner"],
            "released_at": row["released_at"],
            "guidance": json.loads(row["guidance_json"]),
            "clauses": json.loads(row["clauses_json"]),
            "placeholders": json.loads(row["placeholders_json"]),
            "body_template": row["body_template"],
            "content_hash": row["content_hash"],
            "readable": bool(row["readable"]),
            "correction_note": row["correction_note"],
            "created_at": row["created_at"],
        }

    def _insert_version_row(
        self, db: sqlite3.Connection, version: dict[str, Any], created_at: str
    ) -> None:
        content_hash = version.get("content_hash") or version_content_hash(version)
        db.execute(
            """
            INSERT INTO pc_template_versions (
                version_id, template_code, template_name, version, owner, released_at,
                guidance_json, clauses_json, placeholders_json, body_template,
                content_hash, readable, correction_note, created_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                version["version_id"],
                version["template_code"],
                version["template_name"],
                version["version"],
                version.get("owner", ""),
                version.get("released_at", now_iso()),
                json.dumps(version.get("guidance", []), ensure_ascii=False),
                json.dumps(version.get("clauses", []), ensure_ascii=False),
                json.dumps(version.get("placeholders", []), ensure_ascii=False),
                version.get("body_template", ""),
                content_hash,
                1 if version.get("readable", True) else 0,
                version.get("correction_note", ""),
                created_at,
            ),
        )

    # ------------------------------------------------------- template versions
    def list_versions(self, template_code: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM pc_template_versions"
        params: tuple[Any, ...] = ()
        if template_code:
            sql += " WHERE template_code=?"
            params = (template_code,)
        sql += " ORDER BY created_at ASC, rowid ASC"
        with closing(self.connect()) as db:
            rows = db.execute(sql, params).fetchall()
        return [self._version_row_to_dict(r) for r in rows]

    def get_version(self, version_id: str) -> dict[str, Any] | None:
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT * FROM pc_template_versions WHERE version_id=?", (version_id,)
            ).fetchone()
        return self._version_row_to_dict(row) if row else None

    def insert_version(self, version: dict[str, Any]) -> dict[str, Any]:
        created_at = now_iso()
        with closing(self.connect()) as db, db:
            self._insert_version_row(db, version, created_at)
            if not db.execute(
                "SELECT 1 FROM pc_content_events WHERE version_id=? AND reason='发布新版本'",
                (version["version_id"],),
            ).fetchone():
                db.execute(
                    """INSERT INTO pc_content_events
                       (event_id, version_id, readable, reason, actor, created_at)
                       VALUES (?,?,?,?,?,?)""",
                    (
                        new_id("EVT"),
                        version["version_id"],
                        1,
                        "发布新版本",
                        version.get("owner", ""),
                        created_at,
                    ),
                )
        return self.get_version(version["version_id"])  # type: ignore[return-value]

    def set_content_readable(
        self, version_id: str, readable: bool, reason: str, actor: str
    ) -> dict[str, Any] | None:
        ts = now_iso()
        with closing(self.connect()) as db, db:
            cur = db.execute(
                "UPDATE pc_template_versions SET readable=? WHERE version_id=?",
                (1 if readable else 0, version_id),
            )
            if cur.rowcount == 0:
                return None
            db.execute(
                """INSERT INTO pc_content_events
                   (event_id, version_id, readable, reason, actor, created_at)
                   VALUES (?,?,?,?,?,?)""",
                (
                    new_id("EVT"),
                    version_id,
                    1 if readable else 0,
                    reason or ("模板原文恢复可读" if readable else "模板原文暂时不可读（演练故障）"),
                    actor,
                    ts,
                ),
            )
        return self.get_version(version_id)

    def list_content_events(self, version_id: str) -> list[dict[str, Any]]:
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT * FROM pc_content_events WHERE version_id=? ORDER BY rowid ASC",
                (version_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------ drafts
    def insert_draft(self, draft: dict[str, Any]) -> dict[str, Any]:
        ts = now_iso()
        with closing(self.connect()) as db, db:
            db.execute(
                """INSERT INTO pc_drafts (
                    draft_id, draft_no, title, filled_by, party, amount,
                    template_version_id, values_json, submitted_body, body_hash,
                    status, last_receipt_id, hold_reason, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    draft["draft_id"],
                    draft.get("draft_no", ""),
                    draft["title"],
                    draft.get("filled_by", ""),
                    draft.get("party", ""),
                    str(draft.get("amount", "") if draft.get("amount") is not None else ""),
                    draft["template_version_id"],
                    json.dumps(draft.get("values", {}), ensure_ascii=False),
                    draft["submitted_body"],
                    draft["body_hash"],
                    draft.get("status", "填写中"),
                    draft.get("last_receipt_id"),
                    draft.get("hold_reason"),
                    ts,
                    ts,
                ),
            )
        return self.get_draft(draft["draft_id"])  # type: ignore[return-value]

    @staticmethod
    def _draft_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "draft_id": row["draft_id"],
            "draft_no": row["draft_no"],
            "title": row["title"],
            "filled_by": row["filled_by"],
            "party": row["party"],
            "amount": row["amount"],
            "template_version_id": row["template_version_id"],
            "values": json.loads(row["values_json"]),
            "submitted_body": row["submitted_body"],
            "body_hash": row["body_hash"],
            "status": row["status"],
            "last_receipt_id": row["last_receipt_id"],
            "hold_reason": row["hold_reason"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def get_draft(self, draft_id: str) -> dict[str, Any] | None:
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT * FROM pc_drafts WHERE draft_id=?", (draft_id,)
            ).fetchone()
        return self._draft_row_to_dict(row) if row else None

    def list_drafts(self) -> list[dict[str, Any]]:
        with closing(self.connect()) as db:
            rows = db.execute("SELECT * FROM pc_drafts ORDER BY rowid ASC").fetchall()
        return [self._draft_row_to_dict(r) for r in rows]

    def update_draft_state(
        self,
        draft_id: str,
        *,
        status: str | None = None,
        last_receipt_id: str | None = None,
        hold_reason: str | None = "UNCHANGED",
    ) -> None:
        sets: list[str] = ["updated_at=?"]
        params: list[Any] = [now_iso()]
        if status is not None:
            sets.append("status=?")
            params.append(status)
        if last_receipt_id is not None:
            sets.append("last_receipt_id=?")
            params.append(last_receipt_id)
        if hold_reason != "UNCHANGED":
            sets.append("hold_reason=?")
            params.append(hold_reason)
        params.append(draft_id)
        with closing(self.connect()) as db, db:
            db.execute(
                f"UPDATE pc_drafts SET {', '.join(sets)} WHERE draft_id=?", params
            )

    def next_draft_no(self) -> str:
        with closing(self.connect()) as db:
            count = db.execute("SELECT COUNT(*) AS c FROM pc_drafts").fetchone()["c"]
        return f"DRAFT-{count + 1:04d}"

    # ---------------------------------------------------------------- receipts
    def insert_receipt(self, receipt: dict[str, Any]) -> dict[str, Any]:
        with closing(self.connect()) as db, db:
            db.execute(
                """INSERT INTO pc_receipts (
                    receipt_id, report_id, draft_id, template_version_id,
                    template_content_hash, submitted_body_hash, verdict, decision,
                    report_json, report_hash, template_snapshot_json, seal,
                    interrupt_simulated, issued_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    receipt["receipt_id"],
                    receipt["report_id"],
                    receipt["draft_id"],
                    receipt["template_version_id"],
                    receipt["template_content_hash"],
                    receipt["submitted_body_hash"],
                    receipt["verdict"],
                    receipt["decision"],
                    json.dumps(receipt["report"], ensure_ascii=False),
                    receipt["report_hash"],
                    json.dumps(receipt["template_snapshot"], ensure_ascii=False),
                    receipt["seal"],
                    1 if receipt.get("interrupt_simulated") else 0,
                    receipt["issued_at"],
                ),
            )
        return self.get_receipt(receipt["receipt_id"])  # type: ignore[return-value]

    @staticmethod
    def _receipt_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "receipt_id": row["receipt_id"],
            "report_id": row["report_id"],
            "draft_id": row["draft_id"],
            "template_version_id": row["template_version_id"],
            "template_content_hash": row["template_content_hash"],
            "submitted_body_hash": row["submitted_body_hash"],
            "verdict": row["verdict"],
            "decision": row["decision"],
            "report": json.loads(row["report_json"]),
            "report_hash": row["report_hash"],
            "template_snapshot": json.loads(row["template_snapshot_json"]),
            "seal": row["seal"],
            "interrupt_simulated": bool(row["interrupt_simulated"]),
            "issued_at": row["issued_at"],
        }

    def get_receipt(self, receipt_id: str) -> dict[str, Any] | None:
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT * FROM pc_receipts WHERE receipt_id=?", (receipt_id,)
            ).fetchone()
        return self._receipt_row_to_dict(row) if row else None

    def get_report(self, report_id: str) -> dict[str, Any] | None:
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT * FROM pc_receipts WHERE report_id=?", (report_id,)
            ).fetchone()
        return self._receipt_row_to_dict(row)["report"] if row else None

    def list_receipts_for_draft(self, draft_id: str) -> list[dict[str, Any]]:
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT * FROM pc_receipts WHERE draft_id=? ORDER BY rowid ASC",
                (draft_id,),
            ).fetchall()
        return [self._receipt_row_to_dict(r) for r in rows]

    # ----------------------------------------------------------- registrations
    def find_registration_by_key(self, idempotency_key: str) -> dict[str, Any] | None:
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT * FROM pc_registrations WHERE idempotency_key=?",
                (idempotency_key,),
            ).fetchone()
        return dict(row) if row else None

    def insert_registration(self, reg: dict[str, Any]) -> dict[str, Any]:
        with closing(self.connect()) as db, db:
            db.execute(
                """INSERT INTO pc_registrations (
                    registration_id, idempotency_key, draft_id, receipt_id, contract_id,
                    outcome, evidence_basis, evidence_verified, legal_review_json,
                    message, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    reg["registration_id"],
                    reg["idempotency_key"],
                    reg["draft_id"],
                    reg["receipt_id"],
                    reg.get("contract_id"),
                    reg.get("outcome", "registered"),
                    reg.get("evidence_basis"),
                    1 if reg.get("evidence_verified") else 0,
                    json.dumps(reg.get("legal_review") or {}, ensure_ascii=False),
                    reg.get("message", ""),
                    now_iso(),
                ),
            )
        return self.find_registration_by_key(reg["idempotency_key"])  # type: ignore[return-value]

    def list_registrations(self) -> list[dict[str, Any]]:
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT * FROM pc_registrations ORDER BY rowid ASC"
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["evidence_verified"] = bool(item["evidence_verified"])
            item["legal_review"] = json.loads(item.get("legal_review_json") or "{}")
            result.append(item)
        return result

    def insert_attempt(self, attempt: dict[str, Any]) -> None:
        with closing(self.connect()) as db, db:
            db.execute(
                """INSERT INTO pc_register_attempts (
                    attempt_id, idempotency_key, draft_id, receipt_id, outcome, gate,
                    reason, evidence_basis, contract_id, request_json, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    new_id("ATT"),
                    attempt.get("idempotency_key"),
                    attempt.get("draft_id"),
                    attempt.get("receipt_id"),
                    attempt["outcome"],
                    attempt.get("gate"),
                    attempt.get("reason"),
                    attempt.get("evidence_basis"),
                    attempt.get("contract_id"),
                    json.dumps(attempt.get("request", {}), ensure_ascii=False),
                    now_iso(),
                ),
            )

    def list_attempts(self, draft_id: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM pc_register_attempts"
        params: tuple[Any, ...] = ()
        if draft_id:
            sql += " WHERE draft_id=?"
            params = (draft_id,)
        sql += " ORDER BY rowid ASC"
        with closing(self.connect()) as db:
            rows = db.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------- test/drill
    def tamper_receipt_report(self, receipt_id: str, mutate) -> None:
        """演练/测试专用：直接改动已落库报告快照且不重算哈希与印章，模拟证据被篡改。"""
        with closing(self.connect()) as db, db:
            row = db.execute(
                "SELECT report_json FROM pc_receipts WHERE receipt_id=?", (receipt_id,)
            ).fetchone()
            if row is None:
                raise KeyError(receipt_id)
            report = json.loads(row["report_json"])
            mutate(report)
            db.execute(
                "UPDATE pc_receipts SET report_json=? WHERE receipt_id=?",
                (json.dumps(report, ensure_ascii=False), receipt_id),
            )


precheck_repo = PrecheckRepository()
