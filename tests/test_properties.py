"""固定シードから小さな入力を生成し、仕様の不変条件を検証する。"""

from datetime import date, datetime, timedelta
from pathlib import Path
from random import Random
import unittest
from unittest.mock import patch
from uuid import UUID

from test_workflow import R1, R2, ProjectTest
from tora_lib.project import Project
from tora_lib.report import history_records
from tora_lib.revision import digest
from tora_lib.workflow import (
    collect_pending_sources,
    completion_digest,
    confirmation_rows,
    frozen_completion,
    pending,
    review_topics,
)

SEED = 777
CASES = 96
TODAY = date(2026, 1, 10)


def cases():
    # 各ケースだけを再現できるよう、前のケースの乱数消費に依存させない。
    for number in range(CASES):
        seed = SEED + number
        yield seed, Random(seed)


def simple_paths(path, edges):
    """頂点を重ねずに通る経路をすべて列挙する。"""
    for source, target in edges:
        if source == path[-1] and target not in path:
            route = path + [target]
            yield route
            yield from simple_paths(route, edges)


class GraphProperties(unittest.TestCase):
    def test_reachability_and_shortest_distances(self):
        project = Project(Path("."))
        for seed, rng in cases():
            vertices = list(range(rng.randint(1, 7)))
            edges = [(a, b) for a in vertices for b in vertices if rng.random() < 0.25]
            # 孤立点だけのグラフ、自己参照、閉路、重複辺を確実に含める。
            if seed == SEED:
                edges.clear()
            elif seed % 3 == 0:
                edges.append((0, 0))
            elif seed % 3 == 1 and len(vertices) >= 2:
                edges.extend([(0, 1), (1, 0), (0, 1)])
            shuffled = rng.sample(edges, len(edges))
            with self.subTest(seed=seed, vertices=vertices, edges=edges, shuffled=shuffled):
                expected = {}
                for start in vertices:
                    for route in simple_paths([start], set(edges)):
                        pair = (start, route[-1])
                        expected[pair] = min(expected.get(pair, len(vertices)), len(route) - 1)

                for order in (edges, shuffled):
                    project.edges = [{"source": a, "target": b} for a, b in order]
                    for direction in ("upstream", "downstream"):
                        distances = {}
                        for start in vertices:
                            for row in project.paths(start, direction):
                                end, path = row["id"], row["path"]
                                pair = (start, end) if direction == "upstream" else (end, start)
                                self.assertNotIn(pair, distances)
                                distances[pair] = row["distance"]
                                self.assertEqual((path[0], path[-1]), (start, end))
                                self.assertEqual(len(set(path)), len(path))
                                self.assertEqual(len(path) - 1, row["distance"])
                                route = path if direction == "upstream" else path[::-1]
                                self.assertTrue(all(edge in edges for edge in zip(route, route[1:])))
                        self.assertEqual(distances, expected)


class DigestProperties(unittest.TestCase):
    def test_mapping_order_and_array_order(self):
        for seed, rng in cases():
            def mapping():
                keys = rng.sample(["名前", "a", "A", "0", "空", "🌱"], rng.randint(2, 6))
                return {key: rng.choice([None, False, 0, 1.5, "文字", rng.randrange(100)]) for key in keys}

            def reorder(value):
                if isinstance(value, dict):
                    keys = rng.sample(list(value), len(value))
                    if keys == list(value):
                        keys.reverse()
                    return {key: reorder(value[key]) for key in keys}
                if isinstance(value, list):
                    return [reorder(item) for item in value]
                return value

            data = {"設定": mapping(), "行": [mapping() for _ in range(rng.randint(1, 5))],
                    "順": rng.sample(range(10), rng.randint(2, 10))}
            reordered = reorder(data)
            with self.subTest(seed=seed, data=data, reordered=reordered):
                self.assertEqual(digest(data), digest(reordered))
                self.assertNotEqual(digest(data), digest({**data, "順": data["順"][::-1]}))


class HistoryProperties(ProjectTest):
    def test_interleaved_topics(self):
        for seed, rng in cases():
            # 各論点の最終状態を先に決め、論点内の順序を保ったまま履歴を混ぜる。
            streams = {}
            questions, confirmations, accepted = set(), set(), {}
            for topic in ("入力", "表示", "保存", "削除", "検索", "出力"):
                question = {"type": "question", "topic": topic}
                check = rng.choice([{"type": "confirmation", "topic": topic, "owner": "依頼者", "evidence": "回答"},
                                    {"type": "recheck", "topic": topic}])
                decision = {"type": "decision", "topic": topic, "outcome": "resolved", "actor": "依頼者", "reason": "合意"}
                waiver = {**self.exception("current", topic), "expires": TODAY.isoformat()}
                stream = [question, check, waiver, decision]
                if rng.choice([True, False]):
                    stream[0] = {"type": "interview", "agreed": [], "unresolved": [topic]}
                state = rng.choice(["resolved", "question", "recheck", "accepted", "expired", "old"])
                if state == "question":
                    stream.append(question)
                    questions.add(topic)
                elif state != "resolved":
                    stream.append(check)
                    confirmations.add(topic)
                    if state == "accepted":
                        stream.append(waiver)
                        accepted[topic] = waiver.copy()
                    elif state == "expired":
                        stream.append({**waiver, "expires": (TODAY - timedelta(days=1)).isoformat()})
                    elif state == "old":
                        stream.append({**waiver, "revision": "old"})
                streams[topic] = stream
            records = []
            while streams:
                topic = rng.choice(list(streams))
                records.append(streams[topic].pop(0))
                if not streams[topic]:
                    del streams[topic]
            with self.subTest(seed=seed, records=records):
                unresolved, topics, waived = pending(records, "current", TODAY)
                self.assertEqual(unresolved, sorted(questions))
                self.assertEqual(set(topics), confirmations)
                self.assertEqual({key: waived[key] for key in topics if waived.get(key)}, accepted)

    def test_completion_with_mixed_evidence(self):
        # 実際に成立した履歴を一度だけ作り、以降はメモリ上で検証する。
        with patch("tora_lib.workflow.datetime") as clock, patch("tora_lib.approval.uuid4", return_value=UUID(int=777)):
            clock.now.return_value = datetime(2026, 1, 10, 12)
            revision = self.sample()["revision"]
            semantic = self.start_verification(revision)
            waiver = {**self.exception(revision, R1), "implementation": semantic["implementation"],
                      "expires": TODAY.isoformat()}
            self.append({**semantic, "target": R1, "result": "partial"}, {**semantic, "target": R2}, waiver)
            completion = self.complete(at="2026-01-10T00:30:00+09:00")
        change = self.read(self.change)
        prefix = change["records"][:-1]
        # 承認から実装までの順序を保ち、独立した検証結果は任意の順に置く。
        start = next(i for i, row in enumerate(prefix) if row["type"] == "test_plan")
        checks = prefix[start + 1:]
        old = "0" * 64
        test = next(row for row in prefix if row["type"] == "test")
        noise = [
            {**test, "input": old, "result": "fail"},
            {**test, "implementation": old, "result": "fail"},
            {**semantic, "target": R2, "revision": old, "result": "fail"},
            {**semantic, "target": R2, "implementation": old, "result": "fail"},
        ]
        for seed, rng in cases():
            records = prefix[:start + 1] + rng.sample(checks, len(checks))
            # 同じ版での再判定は、先行する失敗を上書きする。
            if rng.choice([True, False]):
                records.insert(start + 1, {**test, "result": "fail"})
            for row in rng.sample(noise, rng.randint(1, len(noise))):
                records.insert(rng.randrange(len(records) + 1), row)
            # 期限当日は現地日付で有効。異なる版や最新の未合格結果は完了を妨げる。
            fault = rng.choice(["none", "none", "revision", "implementation", "test", "semantic", "order"])
            offset = rng.choice([-1, 0, 1]) if fault == "none" else 0
            exception = {**waiver, "expires": (TODAY + timedelta(days=offset)).isoformat()}
            if fault in ("revision", "implementation"):
                exception[fault] = old
            records[records.index(waiver)] = exception
            if fault == "test":
                records.append({**test, "result": "fail"})
            if fault == "semantic":
                records.append({**semantic, "target": R2, "result": "fail"})
            if fault == "order":
                # 必須の順序を一か所だけ逆転させ、完了記録の検証で拒否されることを確認する。
                before, after = rng.choice([("review", "presentation"), ("approval", "boundary"),
                                           ("boundary", "implementation")])
                first = next(i for i, row in enumerate(records) if row["type"] == before)
                second = next(i for i, row in enumerate(records) if row["type"] == after)
                records[first], records[second] = records[second], records[first]
            used = {**completion["exceptions"][0], "expires": exception["expires"]}
            evidence = {**completion, "exceptions": [used]}
            evidence["completion_digest"] = completion_digest(change["id"], records, evidence)
            suffix = rng.sample([*noise, {"type": "question", "topic": "追加"}, {**waiver, "expires": "2000-01-01"},
                                 {**test, "result": "fail"}, {**semantic, "target": R1, "result": "error"}], 4)
            with self.subTest(seed=seed, fault=fault, offset=offset, records=records, evidence=evidence, suffix=suffix):
                valid = fault == "none" and offset >= 0
                history = [*records, evidence]
                self.assertEqual(frozen_completion(change, history), evidence if valid else None)
                history.extend(suffix)
                self.assertEqual(frozen_completion(change, history), evidence if valid else None)
                if valid:
                    self.assertEqual(history_records({**change, "records": history}, {"phase": "完了"}), records)


class ConfirmationProperties(unittest.TestCase):
    def test_overlaps_and_unit_exceptions(self):
        for seed, rng in cases():
            nodes, units, groups = {}, {}, []
            expected_approval = {}
            # 互いに素な項目群を作り、群内の隣接項目を影響候補でつなぐ。
            # 同じ文言でも群をまたぐ行は生じず、各群の出典は一行に集まる。
            for group in range(rng.randint(2, 4)):
                keys = [f"項目{group}-{i}" for i in range(rng.randint(2, 5))]
                rng.shuffle(keys)
                topic = rng.choice(["共通", "別件"])
                for key in keys:
                    nodes[key] = {"pending_confirmations": [{"what": topic, "blocks": "レビュー"}]}
                anchor = f"対象{group}"
                targets = rng.sample(keys[1:], rng.randint(1, len(keys) - 1))
                waived = rng.choice([True, False])
                units[anchor] = (targets, [], topic if waived else None)
                expected_approval[anchor] = [] if waived else [(topic, key) for key in targets]
                expected = set() if waived else {(anchor, key) for key in targets}
                # 先に連結を保証し、さらに任意の重なりを加える。
                overlaps = [list(pair) for pair in zip(keys, keys[1:])]
                overlaps.append(rng.sample(keys, rng.randint(1, len(keys))))
                rng.shuffle(overlaps)
                for i, impacts in enumerate(overlaps):
                    ident = f"影響{group}-{i}"
                    units[ident] = ([], impacts, None)
                    expected_approval[ident] = []
                    expected.update((ident, key) for key in impacts)
                groups.append((topic, None if waived else anchor, expected))

                # 一つの項目に二つの論点を置き、片方だけを別単位で例外にする。
                key = keys[0]
                other = f"個別{group}"
                nodes[key]["pending_confirmations"].append({"what": other, "blocks": "作成"})
                ident = f"例外{group}"
                units[ident] = (keys, [], topic)
                expected_approval[ident] = [(other, key)]
                groups.append((other, ident, {(ident, key)} | {(u, k) for u, k in expected if k == key}))

            with self.subTest(seed=seed, nodes=nodes, units=units):
                sources = {}
                for ident, (targets, impacts, exception) in units.items():
                    checked = set(targets + impacts)
                    change = {"id": ident, "targets": {"add": targets}}
                    unit = {"revision": ident, "impact_candidates": impacts}
                    records = [{"type": "exception", "topic": exception, "revision": ident,
                                "expires": TODAY.isoformat()}] if exception else []
                    sources[ident] = collect_pending_sources(nodes, change, unit, records, TODAY, set(targets), checked)
                    expected = {topic for topic, _, pairs in groups if any(u == ident for u, _ in pairs)}
                    self.assertEqual(set(review_topics(sources[ident])[1]), expected)
                rows, approval = confirmation_rows(sources)
                shuffled = {ident: rng.sample(sources[ident], len(sources[ident]))
                            for ident in rng.sample(list(sources), len(sources))}
                self.assertEqual(confirmation_rows(shuffled), (rows, approval))
                self.assertEqual(len(rows), len(groups))
                for topic, anchor, expected in groups:
                    matching = [row for row in rows if row.topic == topic
                                and any((s.unit, s.source_id) in expected for s in row.sources)]
                    self.assertEqual(len(matching), 1)
                    row = matching[0]
                    if anchor is None:
                        self.assertEqual(row.kind, "item")
                        self.assertIn(row.id, {key for _, key in expected})
                    else:
                        self.assertEqual((row.kind, row.id), ("change", anchor))
                    self.assertCountEqual([(s.unit, s.source_id) for s in row.sources], expected)
                self.assertEqual(approval.keys(), expected_approval.keys())
                for ident, expected in expected_approval.items():
                    self.assertCountEqual([(row.topic, s.source_id) for row in approval[ident] for s in row.sources],
                                          expected)
