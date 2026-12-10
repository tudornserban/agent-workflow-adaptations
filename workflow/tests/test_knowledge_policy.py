from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from workflow.config_loader import load_project_config
from workflow.knowledge.policy import (
    CROSS_PROJECT_ORDER,
    ScopeContext,
    compile_scope_sql,
    mint_scope_token,
    resolve_scope,
    verify_scope_token,
)
from workflow.knowledge.schema import kb_paths, open_kb_connection

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]


def _seed_test_chunks(conn) -> None:
    rows = [
        # game-a (universe=eldoria)
        ("game-a:spec:physics", "game-a", "Game A", "game", "eldoria", "canonical", "spec", "L3", "physics", "feat-1"),
        ("game-a:spec:audio", "game-a", "Game A", "game", "eldoria", "canonical", "spec", "L3", "audio", "feat-2"),
        ("game-a:iface:shared", "game-a", "Game A", "game", "eldoria", "canonical", "interface_contract", "interface", None, None),
        ("game-a:iface:audio", "game-a", "Game A", "game", "eldoria", "canonical", "interface_contract", "interface", "audio", None),
        ("game-a:adr:001", "game-a", "Game A", "game", "eldoria", "canonical", "adr", "L3", None, None),
        ("game-a:l0:index", "game-a", "Game A", "game", "eldoria", "canonical", "strategic_doc", "L0", None, None),
        ("game-a:asset:hero", "game-a", "Game A", "game", "eldoria", "canonical", "game_asset", "asset", None, None),
        ("ep:game-a:phys", "game-a", "Game A", "game", "eldoria", "episodic", "episodic_note", "episodic", "physics", "feat-1"),
        ("ep:game-a:audio", "game-a", "Game A", "game", "eldoria", "episodic", "episodic_note", "episodic", "audio", "feat-2"),
        ("ep:game-a:shared", "game-a", "Game A", "game", "eldoria", "episodic", "episodic_note", "episodic", None, None),
        # game-b (same universe=eldoria)
        ("game-b:spec:phys", "game-b", "Game B", "game", "eldoria", "canonical", "spec", "L3", "physics", "feat-1"),
        ("game-b:l1:pillar", "game-b", "Game B", "game", "eldoria", "canonical", "strategic_doc", "L1", None, None),
        ("game-b:asset:sword", "game-b", "Game B", "game", "eldoria", "canonical", "game_asset", "asset", None, None),
        ("ep:game-b:note", "game-b", "Game B", "game", "eldoria", "episodic", "episodic_note", "episodic", None, None),
        # game-c (different universe=neon)
        ("game-c:l1:pillar", "game-c", "Game C", "game", "neon", "canonical", "strategic_doc", "L1", None, None),
        ("game-c:asset:cyber", "game-c", "Game C", "game", "neon", "canonical", "game_asset", "asset", None, None),
        ("ep:game-c:note", "game-c", "Game C", "game", "neon", "episodic", "episodic_note", "episodic", None, None),
        # coreengine (universe=None)
        ("coreengine:iface:rng", "coreengine", "CoreEngine", "library", None, "canonical", "interface_contract", "interface", None, None),
        ("coreengine:l1:arch", "coreengine", "CoreEngine", "library", None, "canonical", "strategic_doc", "L1", None, None),
        ("ep:coreengine:note", "coreengine", "CoreEngine", "library", None, "episodic", "episodic_note", "episodic", None, None),
    ]
    with conn:
        for (
            chunk_id,
            project_id,
            project_name,
            project_type,
            universe,
            authority,
            doc_type,
            kb_level,
            module_id,
            feature_id,
        ) in rows:
            conn.execute(
                """
                INSERT INTO chunks (
                    chunk_id, project_id, project_name, project_type, universe,
                    authority, doc_type, kb_level, module_id, feature_id,
                    title, summary, body, embed_text, est_tokens, content_hash, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    chunk_id,
                    project_id,
                    project_name,
                    project_type,
                    universe,
                    authority,
                    doc_type,
                    kb_level,
                    module_id,
                    feature_id,
                    chunk_id,
                    chunk_id,
                    chunk_id,
                    chunk_id,
                    5,
                    f"hash-{chunk_id}",
                    "2026-12-10T00:00:00Z",
                ),
            )


def _query_ids(conn, where_sql: str, params: dict[str, object]) -> set[str]:
    rows = conn.execute(f"SELECT c.chunk_id FROM chunks c WHERE {where_sql}", params).fetchall()
    return {row["chunk_id"] for row in rows}


class TestKnowledgePolicy(unittest.TestCase):
    def test_compile_scope_sql_role_profiles_and_module_isolation(self) -> None:
        cfg = load_project_config(WORKFLOW_ROOT)
        self.assertEqual(CROSS_PROJECT_ORDER, {"none": 0, "universe": 1, "portfolio": 2})

        # implementer requires active project_id
        with self.assertRaises(ValueError):
            resolve_scope("implementer", cfg)
        with self.assertRaises(ValueError):
            compile_scope_sql(
                ScopeContext(
                    role="implementer",
                    project_id=None,
                    universe=None,
                    cross_project_read="none",
                    allowed_doc_types=["spec"],
                    allowed_kb_levels=["L3"],
                    include_episodic=True,
                    max_fetch_tokens=2500,
                )
            )

        conn = open_kb_connection(Path(":memory:"))
        try:
            _seed_test_chunks(conn)

            # 1. implementer with module_id="physics"
            impl_scope = resolve_scope("implementer", cfg, project_id="game-a", module_id="physics")
            self.assertFalse(impl_scope.token_bound)
            self.assertEqual(impl_scope.cross_project_read, "none")
            self.assertEqual(impl_scope.max_fetch_tokens, 2500)
            where_sql, params = compile_scope_sql(impl_scope)
            self.assertTrue(all(k.startswith("scope_") for k in params))
            impl_ids = _query_ids(conn, where_sql, params)
            self.assertEqual(
                impl_ids,
                {
                    "game-a:spec:physics",
                    "game-a:iface:shared",
                    "game-a:adr:001",
                    "ep:game-a:phys",
                    "ep:game-a:shared",
                },
            )

            # 2. planner with cross_project_read="universe"
            planner_scope = resolve_scope("planner", cfg, project_id="game-a", universe="eldoria")
            self.assertEqual(planner_scope.cross_project_read, "universe")
            where_sql, params = compile_scope_sql(planner_scope)
            planner_ids = _query_ids(conn, where_sql, params)
            self.assertEqual(
                planner_ids,
                {
                    "game-a:spec:physics",
                    "game-a:spec:audio",
                    "game-a:iface:shared",
                    "game-a:iface:audio",
                    "game-a:adr:001",
                    "game-a:l0:index",
                    "ep:game-a:phys",
                    "ep:game-a:audio",
                    "ep:game-a:shared",
                    "game-b:spec:phys",
                    "game-b:l1:pillar",
                    "coreengine:iface:rng",
                    "coreengine:l1:arch",
                },
            )
            # Even if allow_cross_project_episodic=True is requested, universe role keeps episodic isolated
            where_sql_ep, params_ep = compile_scope_sql(planner_scope, allow_cross_project_episodic=True)
            self.assertEqual(_query_ids(conn, where_sql_ep, params_ep), planner_ids)

            # 3. asset-planner with cross_project_read="portfolio"
            ap_scope = resolve_scope("asset-planner", cfg, project_id="game-a")
            self.assertEqual(ap_scope.cross_project_read, "portfolio")
            where_sql, params = compile_scope_sql(ap_scope)
            ap_ids = _query_ids(conn, where_sql, params)
            self.assertEqual(
                ap_ids,
                {
                    "game-a:l0:index",
                    "game-a:asset:hero",
                    "ep:game-a:phys",
                    "ep:game-a:audio",
                    "ep:game-a:shared",
                    "game-b:l1:pillar",
                    "game-b:asset:sword",
                    "game-c:l1:pillar",
                    "game-c:asset:cyber",
                    "coreengine:l1:arch",
                },
            )

            # Portfolio role explicitly requesting cross-project episodic sees portfolio episodic notes
            where_sql_port_ep, params_port_ep = compile_scope_sql(ap_scope, allow_cross_project_episodic=True)
            ap_ep_ids = _query_ids(conn, where_sql_port_ep, params_port_ep)
            self.assertIn("ep:game-b:note", ap_ep_ids)
            self.assertIn("ep:game-c:note", ap_ep_ids)
            self.assertIn("ep:coreengine:note", ap_ep_ids)

            # Invalid table_alias rejected
            with self.assertRaises(ValueError):
                compile_scope_sql(impl_scope, table_alias="c; DROP TABLE chunks--")
        finally:
            conn.close()

    def test_scope_token_mint_verify_tamper_expiry_and_non_widening(self) -> None:
        cfg = load_project_config(WORKFLOW_ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            kb_dir = Path(tmp) / ".workflow-kb"

            # Non-coordinator rejected
            for bad_role in ("planner", "implementer", "reviewer", "workflow-architect", "designer"):
                with self.assertRaises(PermissionError):
                    mint_scope_token(
                        kb_dir,
                        minter_role=bad_role,
                        target_role="implementer",
                        project_id="game-a",
                        config=cfg,
                    )

            # Mint valid implementer token; attempt to ask for wider cross_project_read/doc_types/levels/budget caps cleanly
            minted = mint_scope_token(
                kb_dir,
                minter_role="coordinator",
                target_role="implementer",
                project_id="game-a",
                config=cfg,
                universe="eldoria",
                cross_project_read="portfolio",
                module_id="physics",
                allowed_doc_types=["*", "strategic_doc", "spec", "interface_contract"],
                allowed_kb_levels=["L0", "L3", "interface"],
                max_fetch_tokens=99999,
                ttl_minutes=60,
            )
            token = minted["token"]
            self.assertEqual(token.count("."), 1)

            key_path = kb_paths(kb_dir)["scope_key_path"]
            self.assertTrue(key_path.is_file())
            self.assertEqual(len(key_path.read_bytes()), 32)
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(key_path.stat().st_mode), 0o600)

            claims = verify_scope_token(kb_dir, token)
            self.assertEqual(claims["role"], "implementer")
            self.assertEqual(claims["project_id"], "game-a")
            self.assertEqual(claims["cross_project_read"], "none")
            self.assertEqual(claims["module_id"], "physics")
            self.assertEqual(claims["allowed_doc_types"], ["spec", "interface_contract"])
            self.assertEqual(claims["allowed_kb_levels"], ["L3", "interface"])
            self.assertEqual(claims["max_fetch_tokens"], 2500)

            # Default cross_project_read when project_id supplied is "none" even for portfolio role
            ap_minted = mint_scope_token(
                kb_dir,
                minter_role="coordinator",
                target_role="asset-planner",
                project_id="game-a",
                config=cfg,
            )
            self.assertEqual(verify_scope_token(kb_dir, ap_minted["token"])["cross_project_read"], "none")

            # Tampered payload or signature rejected
            payload_b64, sig_b64 = token.split(".", 1)
            padded = payload_b64 + "=" * ((-len(payload_b64)) % 4)
            tampered_payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
            tampered_payload["role"] = "coordinator"
            tampered_b64 = (
                base64.urlsafe_b64encode(json.dumps(tampered_payload, separators=(",", ":")).encode("utf-8"))
                .rstrip(b"=")
                .decode("ascii")
            )
            with self.assertRaises(ValueError):
                verify_scope_token(kb_dir, f"{tampered_b64}.{sig_b64}")
            with self.assertRaises(ValueError):
                verify_scope_token(kb_dir, f"{payload_b64}.{'A' * len(sig_b64)}")
            with self.assertRaises(ValueError):
                verify_scope_token(kb_dir, "not-a-valid-token")

            # Expired token rejected
            with mock.patch("workflow.knowledge.policy.time.time", return_value=claims["exp"] + 1):
                with self.assertRaises(ValueError):
                    verify_scope_token(kb_dir, token)

            # Non-widening in resolve_scope: wider role, different project_id, or different module_id rejected
            with self.assertRaises(PermissionError):
                resolve_scope("coordinator", cfg, kb_dir=kb_dir, project_id="game-a", scope_token=token)
            with self.assertRaises(PermissionError):
                resolve_scope("implementer", cfg, kb_dir=kb_dir, project_id="game-b", scope_token=token)
            with self.assertRaises(PermissionError):
                resolve_scope("implementer", cfg, kb_dir=kb_dir, project_id="game-a", module_id="audio", scope_token=token)

            # Valid resolve_scope with token retains token pins even if optional args are omitted
            resolved = resolve_scope("implementer", cfg, kb_dir=kb_dir, scope_token=token)
            self.assertTrue(resolved.token_bound)
            self.assertEqual(resolved.role, "implementer")
            self.assertEqual(resolved.project_id, "game-a")
            self.assertEqual(resolved.module_id, "physics")
            self.assertEqual(resolved.cross_project_read, "none")
            self.assertEqual(resolved.allowed_doc_types, ["spec", "interface_contract"])
            self.assertEqual(resolved.allowed_kb_levels, ["L3", "interface"])
            self.assertEqual(resolved.max_fetch_tokens, 2500)

            # Minting "portfolio" for planner ("universe" role max) caps to "universe"
            planner_minted = mint_scope_token(
                kb_dir,
                minter_role="coordinator",
                target_role="planner",
                project_id="game-a",
                config=cfg,
                cross_project_read="portfolio",
                allowed_doc_types=["*"],
            )
            planner_claims = verify_scope_token(kb_dir, planner_minted["token"])
            self.assertEqual(planner_claims["cross_project_read"], "universe")
            self.assertEqual(planner_claims["allowed_doc_types"], cfg["roles"]["planner"]["knowledge_read"]["allowed_doc_types"])

            # Token with module_id=None can be narrowed by caller, never widened
            narrowed = resolve_scope("planner", cfg, kb_dir=kb_dir, module_id="physics", scope_token=planner_minted["token"])
            self.assertEqual(narrowed.module_id, "physics")

            # Token with universe=None (and cross_project_read="universe") cannot be widened by caller universe=
            self.assertIsNone(planner_claims["universe"])
            with self.assertRaises(PermissionError):
                resolve_scope(
                    "planner",
                    cfg,
                    kb_dir=kb_dir,
                    universe="neon",
                    scope_token=planner_minted["token"],
                )

            # Non-finite exp (NaN / Inf) must be rejected even with a valid signature
            secret = key_path.read_bytes()
            nan_b64 = base64.urlsafe_b64encode(
                json.dumps(
                    {
                        "role": "implementer",
                        "project_id": "game-a",
                        "cross_project_read": "none",
                        "allowed_doc_types": ["spec"],
                        "allowed_kb_levels": ["L3"],
                        "max_fetch_tokens": 100,
                        "exp": 0,
                    }
                )
                .replace('"exp": 0', '"exp": NaN')
                .encode("utf-8")
            ).rstrip(b"=").decode("ascii")
            nan_sig = (
                base64.urlsafe_b64encode(hmac.new(secret, nan_b64.encode("ascii"), hashlib.sha256).digest())
                .rstrip(b"=")
                .decode("ascii")
            )
            with self.assertRaises(ValueError):
                verify_scope_token(kb_dir, f"{nan_b64}.{nan_sig}")

            # Missing .scope_key fails closed
            empty_kb = Path(tmp) / "missing-key-kb"
            with self.assertRaises(ValueError):
                verify_scope_token(empty_kb, token)

    def test_feature_narrowing_include_episodic_false_and_config_caps(self) -> None:
        cfg = load_project_config(WORKFLOW_ROOT)
        conn = open_kb_connection(Path(":memory:"))
        try:
            _seed_test_chunks(conn)

            # feature_id narrowing excludes sibling feature specs/episodic notes while preserving NULL/shared rows
            feat_scope = resolve_scope("implementer", cfg, project_id="game-a", feature_id="feat-1")
            where_sql, params = compile_scope_sql(feat_scope)
            self.assertEqual(
                _query_ids(conn, where_sql, params),
                {
                    "game-a:spec:physics",
                    "game-a:iface:shared",
                    "game-a:iface:audio",
                    "game-a:adr:001",
                    "ep:game-a:phys",
                    "ep:game-a:shared",
                },
            )

            # include_episodic=False excludes episodic notes even if episodic_note is in allowed_doc_types
            no_ep_scope = ScopeContext(
                role="implementer",
                project_id="game-a",
                universe=None,
                cross_project_read="none",
                allowed_doc_types=["spec", "episodic_note"],
                allowed_kb_levels=["L3", "episodic"],
                include_episodic=False,
                max_fetch_tokens=1000,
            )
            where_sql, params = compile_scope_sql(no_ep_scope)
            self.assertEqual(
                _query_ids(conn, where_sql, params),
                {"game-a:spec:physics", "game-a:spec:audio"},
            )

            # Empty allowlists fail closed (return zero rows)
            empty_dt_scope = ScopeContext(
                role="implementer",
                project_id="game-a",
                universe=None,
                cross_project_read="none",
                allowed_doc_types=[],
                allowed_kb_levels=["L3"],
                include_episodic=True,
                max_fetch_tokens=1000,
            )
            where_sql, params = compile_scope_sql(empty_dt_scope)
            self.assertEqual(_query_ids(conn, where_sql, params), set())

            # Config overrides further cap verified token claims
            with tempfile.TemporaryDirectory() as tmp:
                kb_dir = Path(tmp) / ".workflow-kb"
                tok = mint_scope_token(
                    kb_dir,
                    minter_role="coordinator",
                    target_role="implementer",
                    project_id="game-a",
                    config=cfg,
                )["token"]
                restricted_cfg = load_project_config(WORKFLOW_ROOT)
                restricted_cfg["roles"]["implementer"]["knowledge_read"]["allowed_doc_types"] = ["spec"]
                restricted_cfg["roles"]["implementer"]["knowledge_read"]["max_fetch_tokens"] = 900
                restricted_cfg["roles"]["implementer"]["knowledge_read"]["include_episodic"] = False
                capped = resolve_scope("implementer", restricted_cfg, kb_dir=kb_dir, scope_token=tok)
                self.assertEqual(capped.allowed_doc_types, ["spec"])
                self.assertEqual(capped.max_fetch_tokens, 900)
                self.assertFalse(capped.include_episodic)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
