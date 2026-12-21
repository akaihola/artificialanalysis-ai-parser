import contextlib
import copy
import gzip
import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

SPEC = importlib.util.spec_from_file_location(
    "parser", Path(__file__).resolve().parents[1] / "artificialanalysis.ai-parser.py"
)
assert SPEC is not None and SPEC.loader is not None
parser = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(parser)

FIXTURES = Path(__file__).parent / "fixtures"
LIVEBENCH_INPUT = (
    (FIXTURES / "livebench.csv").read_bytes(),
    json.loads((FIXTURES / "livebench-categories.json").read_text()),
    json.loads((FIXTURES / "livebench-metadata.json").read_text()),
)

ROW: dict = {
    "label": "Test model",
    "model": {"slug": "test", "intelligenceIndex": 42, "aime25": 0.75},
    "pricing": {
        "price1mInputTokens": 1, "price1mOutputTokens": 2, "costPerTask": 0.5,
    },
}


def stream(key, values):
    return ('1:' + json.dumps({key: values}, separators=(",", ":"))).encode()


# The models leaderboard repeats the site navigation: releases (families) and
# a models array that links each variant slug to its release.
def nav(slug="test"):
    return stream("modelsAndReleases", {
        "releases": [{"slug": "test-family", "name": "Test Family", "deprecated": False,
                      "releaseDate": "2026-09-22",
                      "creator": {"slug": "test-lab", "name": "Test Lab", "logo": "/img/logos/t.svg"}}],
        "models": [{"slug": slug, "name": "Test model (Xhigh, Default Fallback)",
                    "releaseSlug": "test-family"}],
    })


def scores(slug="test", **fields):
    """Models leaderboard stream for one slug with a model-level cost."""
    return nav(slug) + b"\n" + stream("models", [
        {"slug": slug, "intelligenceIndexCostPerTask": 0.25,
         "medianEndToEndResponseTimeSeconds": 60, **fields}])


class Download(io.BytesIO):
    status = 200


class ParserTests(unittest.TestCase):
    def setUp(self):
        parser.fetch_model_catalog.cache_clear()

    def test_slugless_leaderboards_preserve_variants(self):
        fixture = json.loads(
            (FIXTURES / "aa-leaderboards-2026-11-14.json").read_text()
        )
        pages = {
            parser.RSC_URL: stream("initialRows", []) + stream("manifest", {
                "path": "/data/providers.txt"}),
            parser.MODELS_RSC_URL: stream("releases", fixture["releases"]) + stream(
                "manifest", {"path": "/data/scores.txt"}),
            "https://artificialanalysis.ai/models": stream("manifest", {
                "path": "/data/endpoints.txt"}) + stream("manifest", {
                    "path": "/data/catalog.txt"}),
            "https://artificialanalysis.ai/data/providers.txt": json.dumps(fixture["rows"]).encode(),
            "https://artificialanalysis.ai/data/scores.txt": json.dumps(fixture["models"]).encode(),
            # The model index has two manifests; only one holds the model catalog.
            "https://artificialanalysis.ai/data/endpoints.txt": b'[{"id":"endpoint"}]',
            "https://artificialanalysis.ai/data/catalog.txt": json.dumps({
                "models": fixture["catalog"]}).encode(),
        }
        with patch.object(parser, "urlopen", side_effect=lambda request, **_: Download(
            pages[request.full_url]
        )) as fetch:
            rows_raw = parser.fetch_rsc()
            models_raw = parser.fetch_rsc(parser.MODELS_RSC_URL)
        self.assertEqual(sum(call.args[0].full_url == "https://artificialanalysis.ai/models"
                             for call in fetch.call_args_list), 1)
        self.assertEqual(len(parser.deduplicate_models(parser.extract_rows(rows_raw))), 3)
        with tempfile.TemporaryDirectory() as directory:
            data = self.run_main(directory, rows_raw, models_raw, minimal=True,
                                 livebench_slug="gpt-6-astra")
        by_slug = {m["slug"]: m for m in data}
        self.assertEqual(set(by_slug), {"glm-4-5v", "gpt-6-astra", "gpt-6-astra-xhigh"})
        for source in fixture["models"]:
            slug = next(m["slug"] for m in fixture["catalog"] if m["id"] == source["id"])
            model = by_slug[slug]
            self.assertEqual(model["family"], source["release"]["slug"])
            self.assertEqual(model["deprecated"], source["deprecated"])
            self.assertEqual(model["cost_per_task"], source.get("intelligenceIndexCostPerTask"))
            self.assertEqual(model["output_tokens_per_second"], source["outputSpeed"])
        self.assertEqual(by_slug["gpt-6-astra"]["provider"], "OpenAI")
        self.assertEqual(by_slug["gpt-6-astra"]["effort"], "max")
        self.assertEqual(by_slug["gpt-6-astra-xhigh"]["effort"], "xhigh")
        self.assertIsNotNone(by_slug["gpt-6-astra"]["livebench_coding"])
        self.assertIsNone(by_slug["gpt-6-astra-xhigh"]["livebench_coding"])

    def test_catalog_supplies_releases_missing_from_leaderboard(self):
        # Since December 2026 the leaderboard has slugs but no releases list.
        model = {"id": "id-1", "slug": "test", "releaseSlug": "test-family",
                 "name": "Test model (Xhigh)", "intelligenceIndexCostPerTask": 0.25,
                 "medianEndToEndResponseTimeSeconds": 60,
                 "scicode": 0, "terminalBench40": 0}
        catalog = [{**model, "releaseDate": "2026-09-22",
                    "release": {"slug": "test-family", "name": "Test Family"},
                    "creator": {"slug": "test-lab", "name": "Test Lab"}}]
        responses = [Download(stream("manifest", {"path": "/data/scores.txt"})),
                     Download(json.dumps([model]).encode())]
        with patch.object(parser, "urlopen", side_effect=responses), patch.object(
            parser, "fetch_model_catalog", return_value=catalog
        ), contextlib.redirect_stdout(io.StringIO()):
            models_raw = parser.fetch_rsc(parser.MODELS_RSC_URL)
        with tempfile.TemporaryDirectory() as directory:
            data = self.run_main(directory, stream("rows", [ROW]), models_raw)
        self.assertEqual({k: data[0][k] for k in [
            "family", "family_name", "lab", "lab_name", "released",
        ]}, {"family": "test-family", "family_name": "Test Family", "lab": "test-lab",
             "lab_name": "Test Lab", "released": "2026-09-22"})

    def test_catalog_mismatch_preserves_output(self):
        fixture = json.loads(
            (FIXTURES / "aa-leaderboards-2026-11-14.json").read_text()
        )
        duplicate = copy.deepcopy(fixture["catalog"][-1])
        duplicate.update(id="other-id", slug="other-variant")
        catalogs = [[], fixture["catalog"] + [duplicate]]
        for catalog in catalogs:
            with self.subTest(catalog_size=len(catalog)), tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "output.json"
                output.write_bytes(b"previous dataset\n")
                page = stream("manifest", {"path": "/data/providers.txt"})
                responses = [Download(page), Download(json.dumps(fixture["rows"]).encode())]
                with patch("sys.argv", ["parser", "--out", str(output)]), patch.object(
                    parser, "urlopen", side_effect=responses
                ), patch.object(parser, "fetch_model_catalog", return_value=catalog), \
                        contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
                    parser.main()
                self.assertEqual(output.read_bytes(), b"previous dataset\n")

    def test_catalog_host_suffix_and_unknown_effort(self):
        catalog = [{"id": "test-id", "slug": "test", "name": "Test model",
                    "release": {"slug": "test-family"}}]
        with patch.object(parser, "fetch_model_catalog", return_value=catalog):
            row = {"label": "Test model (FP8)",
                   "model": {"release": {"slug": "test-family"}}}
            parser.restore_model_slugs([row], "rows", 60)
            self.assertEqual(row["model"]["slug"], "test")
            row["model"].pop("slug")
            row["label"] = "Test model (Xhigh)"
            with self.assertRaisesRegex(ValueError, "no unique catalog model"):
                parser.restore_model_slugs([row], "rows", 60)
            with self.assertRaisesRegex(ValueError, "model ID absent from catalog"):
                parser.restore_model_slugs([{"id": "unknown-id"}], "models", 60)

    def test_response_time_estimate_includes_thinking(self):
        raw = scores(outputSpeed=100, timeToFirstToken=1,
                     timeToFirstAnswerToken=90, intelligenceIndexTimePerTask=999,
                     medianEndToEndResponseTimeSeconds=None)
        model = parser.clean_model(ROW, parser.extract_model_indexes(raw))
        self.assertEqual(model["e2e_response_time_s"], 95)
        self.assertTrue(model["e2e_response_time_estimated"])
        # A provider row's latency must not replace model-level timing.
        row = copy.deepcopy(ROW)
        row["performance"] = {"timeToFirstAnswerToken": 2, "outputSpeed": 500}
        model = parser.clean_model(row, parser.extract_model_indexes(raw))
        self.assertEqual(model["e2e_response_time_s"], 95)

    def test_response_time_estimate_requires_valid_components(self):
        for field in ("timeToFirstAnswerToken", "outputSpeed"):
            for invalid in [None, "$undefined", True, "100", -1,
                            float("nan"), float("inf")]:
                with self.subTest(field=field, invalid=invalid):
                    fields = {"timeToFirstAnswerToken": 90, "outputSpeed": 100,
                              "timeToFirstToken": 1,
                              "medianEndToEndResponseTimeSeconds": None, field: invalid}
                    model = parser.clean_model(
                        ROW, parser.extract_model_indexes(scores(**fields)))
                    self.assertIsNone(model["e2e_response_time_s"])
        raw = scores(outputSpeed=0, timeToFirstAnswerToken=90,
                     medianEndToEndResponseTimeSeconds=None)
        self.assertIsNone(parser.clean_model(ROW, parser.extract_model_indexes(raw))
                          ["e2e_response_time_s"])
        raw = scores(outputSpeed=100, timeToFirstAnswerToken=0,
                     medianEndToEndResponseTimeSeconds=None)
        self.assertEqual(parser.clean_model(ROW, parser.extract_model_indexes(raw))
                         ["e2e_response_time_s"], 5)

    def test_reported_response_time_precedes_estimate(self):
        for reported in [0, 120]:
            with self.subTest(reported=reported):
                raw = scores(outputSpeed=100, timeToFirstAnswerToken=90,
                             medianEndToEndResponseTimeSeconds=reported)
                model = parser.clean_model(ROW, parser.extract_model_indexes(raw))
                self.assertEqual(model["e2e_response_time_s"], reported)
                self.assertFalse(model["e2e_response_time_estimated"])

    def test_no_eligible_response_times_preserves_output(self):
        for deprecated, intelligence, cost in [
            (True, 42, 0.25), (False, None, 0.25), (False, 42, None),
        ]:
            with self.subTest(deprecated=deprecated, intelligence=intelligence, cost=cost):
                other = copy.deepcopy(ROW)
                other["model"].update(slug="other", deprecated=deprecated,
                                      intelligenceIndex=intelligence)
                raw = scores(scicode=0.5, terminalBench40=0.5,
                             medianEndToEndResponseTimeSeconds=None)
                raw += b"\n" + stream("models", [{
                    "slug": "other", "medianEndToEndResponseTimeSeconds": 30,
                    "intelligenceIndexCostPerTask": cost,
                }])
                with tempfile.TemporaryDirectory() as directory:
                    with self.assertRaises(SystemExit):
                        self.run_main(directory, stream("rows", [ROW, other]), raw)
                    self.assertEqual((Path(directory) / "output.json").read_bytes(),
                                     b"previous dataset\n")

    def test_missing_first_answer_never_uses_first_token(self):
        raw = scores(outputSpeed=100, timeToFirstToken=1,
                     medianEndToEndResponseTimeSeconds=None)
        model = parser.clean_model(ROW, parser.extract_model_indexes(raw))
        self.assertIsNone(model["e2e_response_time_s"])
        self.assertFalse(model["e2e_response_time_estimated"])

    def test_current_leaderboard_schema(self):
        fixture = json.loads(
            (FIXTURES / "aa-leaderboards-2026-11-11.json").read_text()
        )
        rows_raw = stream("initialRows", fixture["rows"])
        models_raw = stream("modelsAndReleases", fixture["modelsAndReleases"])
        models_raw += b"\n" + stream("initialModels", fixture["models"])
        with tempfile.TemporaryDirectory() as directory:
            data = self.run_main(directory, rows_raw, models_raw, minimal=True,
                                 livebench_slug="gpt-6-astra")
        by_slug = {m["slug"]: m for m in data}
        self.assertEqual(set(by_slug), {"gpt-6-astra", "glm-4-5v"})
        for source in fixture["models"]:
            model = by_slug[source["slug"]]
            self.assertEqual(model["deprecated"], source["deprecated"])
            scicode = source["scores"].get("scicode")
            terminalbench = source["scores"].get("terminalbench-4-0")
            self.assertEqual(model["coding_index"], scicode * 100 if scicode is not None else None)
            self.assertEqual(
                model["terminalbench_v4_0"],
                terminalbench * 100 if terminalbench is not None else None,
            )
            self.assertEqual(model["output_tokens_per_second"], source["outputSpeed"])
            self.assertEqual(
                model["time_to_first_token_ms"],
                round(source["timeToFirstToken"] * 1000, 1),
            )
            self.assertEqual(
                model["e2e_response_time_s"],
                round(source["timeToFirstAnswerToken"] + 500 / source["outputSpeed"], 2),
            )
            self.assertTrue(model["e2e_response_time_estimated"])
        self.assertEqual(
            by_slug["glm-4-5v"]["math_index"],
            next(m for m in fixture["models"] if m["slug"] == "glm-4-5v")
            ["scores"]["aime-2025"] * 100,
        )

    def test_full_manifest_includes_deprecated_models(self):
        fixture = json.loads(
            (FIXTURES / "aa-leaderboards-2026-11-11.json").read_text()
        )
        for url, key, initial in [
            (parser.RSC_URL, "rows", "initialRows"),
            (parser.MODELS_RSC_URL, "models", "initialModels"),
        ]:
            with self.subTest(url=url):
                values = fixture[key]
                # Public page-data key; this synthetic key is only for this test.
                public_key = bytes(range(32))
                nonce = hashlib.sha256(public_key).digest()[:12]
                payload = gzip.compress(json.dumps(values).encode(), mtime=0)
                encrypted = AESGCM(public_key).encrypt(nonce, payload, None)
                page = stream(initial, [v for v in values if not v.get(
                    "deprecated", v.get("model", {}).get("deprecated"))])
                page += b'\n2:' + json.dumps({"manifest": {
                    "path": "/data/test.txt", "key": public_key.hex(),
                }}).encode()
                responses = [Download(page), Download(encrypted)]
                with patch.object(parser, "urlopen", side_effect=responses) as fetch, \
                        patch.object(parser, "fetch_model_catalog", return_value=[]):
                    raw = parser.fetch_rsc(url)
                if key == "rows":
                    self.assertEqual(parser.extract_rows(raw), values)
                else:
                    indexes = parser.extract_model_indexes(raw)
                    self.assertIn("aime25", indexes["glm-4-5v"])
                self.assertEqual(
                    fetch.call_args_list[1].args[0].full_url,
                    "https://artificialanalysis.ai/data/test.txt",
                )
                self.assertNotIn("rsc", fetch.call_args_list[1].args[0].headers)

    def test_scicode_join_and_scaling(self):
        raw = stream("models", [{"slug": "test"}, {"slug": "other"}])
        raw += b"\n" + stream("models", [
            {"slug": "test", "scicode": 0.25, "codingIndex": 99, "agenticIndex": 8},
            {"slug": "other", "scicode": 0.9},
        ])
        # Later metadata must not erase a score from an earlier array.
        raw += b"\n" + stream("models", [{"slug": "test"}])
        model = parser.clean_model(ROW, parser.extract_model_indexes(raw))
        self.assertEqual(model["coding_index"], 25)
        self.assertEqual(model["agentic_index"], 8)
        self.assertEqual(model["intelligence_index"], 42)
        self.assertEqual(model["math_index"], 75)

    def test_current_score_validation(self):
        row = copy.deepcopy(ROW)
        row["model"].pop("aime25")
        for source, target in [("scicode", "coding_index"),
                               ("terminalbench-4-0", "terminalbench_v4_0"),
                               ("aime-2025", "math_index")]:
            for value in [None, "$undefined", "0.5", True, -1, 1.1,
                          float("nan"), float("inf"), 0, 0.25, 1]:
                with self.subTest(source=source, value=value):
                    raw = stream("initialModels", [
                        {"slug": "test", "scores": {source: value}}
                    ])
                    model = parser.clean_model(row, parser.extract_model_indexes(raw))
                    expected = (value * 100 if isinstance(value, (int, float))
                                and not isinstance(value, bool) and 0 <= value <= 1
                                else None)
                    self.assertEqual(model[target], expected)

    def test_manifest_failure_preserves_output(self):
        public_key = bytes(range(32))
        nonce = hashlib.sha256(public_key).digest()[:12]
        manifest = {"path": "/data/test.txt", "key": public_key.hex()}
        bad_payloads = [b"not ciphertext"] + [
            AESGCM(public_key).encrypt(nonce, value, None) for value in [
                b"not gzip", gzip.compress(b'[{'), gzip.compress(b'{}'),
                gzip.compress(b'[]'), gzip.compress(b'["reference"]'),
                gzip.compress(b'[]')[:-2],
            ]
        ]
        cases: list = [(manifest, payload) for payload in bad_payloads]
        cases += [([], b""), ({"path": "https://example.com/data.txt"}, b""),
                  (manifest, URLError("offline"))]
        for index, (metadata, payload) in enumerate(cases):
            with self.subTest(case=index), tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "output.json"
                output.write_bytes(b"previous dataset\n")
                # A current-only preview must never hide a full-download failure.
                page = stream("initialRows", [ROW])
                page += b'\n2:' + json.dumps({"manifest": metadata}).encode()
                responses = [Download(page), payload if isinstance(payload, Exception)
                             else Download(payload)]
                with patch("sys.argv", ["parser", "--out", str(output)]), patch.object(
                    parser, "urlopen", side_effect=responses
                ), contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
                    parser.main()
                self.assertEqual(output.read_bytes(), b"previous dataset\n")

    def test_terminalbench_join_and_version(self):
        raw = stream("models", [
            {"slug": "test", "terminalBench40": 0.25},
            {"slug": "other", "terminalBench40": 0.9},
        ])
        for later in [{}, {"terminalBench40": None}, {"terminalBench40": True}]:
            raw += b"\n" + stream("models", [{"slug": "test", **later}])
        model = parser.clean_model(ROW, parser.extract_model_indexes(raw))
        self.assertEqual(model["terminalbench_v4_0"], 25)
        self.assertEqual(model["intelligence_index"], 42)
        self.assertEqual(model["math_index"], 75)
        for scores in [{}, {"terminalbenchHard": 0.9, "terminalbenchV21": 0.8},
                       {"slug": "test-other", "terminalBench40": 0.5}]:
            raw = stream("models", [{"slug": "test", **scores}])
            self.assertIsNone(parser.clean_model(ROW, parser.extract_model_indexes(raw))["terminalbench_v4_0"])

    def test_score_validation(self):
        for source, target in [("scicode", "coding_index"),
                               ("terminalBench40", "terminalbench_v4_0")]:
            for value in [None, "$undefined", "0.5", True, False, -0.1, 1.1,
                          float("nan"), float("inf"), -float("inf"), 0, 1, 0.0, 1.0, 0.25]:
                with self.subTest(source=source, value=value):
                    raw = stream("models", [{"slug": "test", source: value}])
                    model = parser.clean_model(ROW, parser.extract_model_indexes(raw))
                    expected = (value * 100 if isinstance(value, (int, float))
                                and not isinstance(value, bool) and 0 <= value <= 1
                                else None)
                    self.assertEqual(model[target], expected)
        for scores in [{}, {"codingIndex": 99}, {"slug": "test-other", "scicode": 0.5}]:
            raw = stream("models", [{"slug": "test", **scores}])
            self.assertIsNone(parser.clean_model(ROW, parser.extract_model_indexes(raw))["coding_index"])

    def run_main(self, directory, rows, scores, minimal=False, livebench=LIVEBENCH_INPUT,
                 livebench_slug="test"):
        output = Path(directory) / "output.json"
        output.write_bytes(b"previous dataset\n")
        args = ["parser", "--out", str(output)] + (["--minimal"] if minimal else [])
        with patch("sys.argv", args), patch.object(
            parser, "fetch_rsc", side_effect=[rows, scores]
        ), patch.object(parser, "fetch_livebench", return_value=livebench,
                        side_effect=livebench if isinstance(livebench, Exception) else None), patch.dict(
            parser.LIVEBENCH_MODELS, {"gpt-6-astra-max": (livebench_slug, "max", None)}
        ), contextlib.redirect_stdout(io.StringIO()):
            parser.main()
        return json.loads(output.read_text())

    def test_success(self):
        for minimal in [False, True]:
            with self.subTest(minimal=minimal), tempfile.TemporaryDirectory() as directory:
                data = self.run_main(directory, stream("rows", [ROW]),
                                     scores(scicode=0, terminalBench40=0), minimal)
                self.assertEqual(data[0]["coding_index"], 0)
                self.assertEqual(data[0]["terminalbench_v4_0"], 0)
                self.assertEqual("agentic_index" in data[0], not minimal)
                self.assertEqual({k: data[0][k] for k in [
                    "family", "family_name", "lab", "lab_name", "released", "effort",
                    "effort_order", "cost_per_task",
                ]}, {
                    "family": "test-family", "family_name": "Test Family", "lab": "test-lab",
                    "lab_name": "Test Lab", "released": "2026-09-22", "effort": "xhigh",
                    "effort_order": 50, "cost_per_task": 0.25,
                })

    def test_terminalbench_output(self):
        for minimal in [False, True]:
            for score in [0, 0.25]:
                with self.subTest(minimal=minimal, score=score), tempfile.TemporaryDirectory() as directory:
                    data = self.run_main(directory, stream("rows", [ROW]),
                                         scores(scicode=0.5, terminalBench40=score), minimal)
                    self.assertEqual(data[0]["terminalbench_v4_0"], score * 100)
                    self.assertEqual(data[0]["coding_index"], 50)

    def test_failed_refresh_preserves_output(self):
        valid = scores(scicode=0.5, terminalBench40=0.5)
        rows = stream("rows", [ROW])
        cases = [(None, valid), (rows, None), (rows, scores()),
                 (rows, scores(scicode=0.5, terminalbenchV40=0.5)),
                 (rows, nav() + b"\n" + stream("models", [{"slug": "other", "scicode": 0.5}])),
                 # Without the navigation block there are no families.
                 (rows, stream("models", [{"slug": "test", "scicode": 0.5, "terminalBench40": 0.5,
                                           "intelligenceIndexCostPerTask": 0.5}]))]
        for section, field, values in [
            ("pricing", "price1mInputTokens", [None]),
            ("model", "deprecated", [True]),
        ]:
            for value in values:
                row = copy.deepcopy(ROW)
                row[section][field] = value
                cases.append((stream("rows", [row]), valid))
        free: dict = copy.deepcopy(ROW)
        free["pricing"].update(price1mInputTokens=0, price1mOutputTokens=0)
        cases.append((stream("rows", [free]), valid))
        # The host row's costPerTask (0.5 in ROW) must not stand in for the model-level cost.
        for value in [None, "$undefined", 0, -1, True, "bad", float("inf"), float("nan")]:
            cases.append((rows, scores(scicode=0.5, terminalBench40=0.5,
                                       intelligenceIndexCostPerTask=value)))
        for i, (rows_raw, models_raw) in enumerate(cases):
            with self.subTest(case=i), tempfile.TemporaryDirectory() as directory:
                with self.assertRaises(SystemExit) as error:
                    self.run_main(directory, rows_raw, models_raw)
                self.assertEqual(error.exception.code, 1)
                self.assertEqual((Path(directory) / "output.json").read_bytes(), b"previous dataset\n")

    def test_parse_effort(self):
        for name, reasoning, expected in [
            ("Claude Opus 5.5 (Xhigh, Default Fallback)", True, ("xhigh", 50)),
            ("Claude Opus 5.5 (xhigh with fallback)", True, ("xhigh", 50)),
            ("Claude Fable 5 (Max, Opus 4.8 Fallback)", True, ("max", 60)),
            ("Claude Fable 5 (with fallback)", True, ("max", 60)),
            ("GPT-6.1 Sol (High)", True, ("high", 40)),
            ("GPT-6 Astra (medium)", True, ("medium", 30)),
            ("GPT-6 Luna (low)", True, ("low", 20)),
            ("GPT-5 (Minimal)", False, ("minimal", 10)),
            ("GPT-6 Sol (Daybreak Blue, max)", True, ("max", 60)),
            ("GLM-5.3 Turbo (max, Based on GLM-5.2)", True, ("max", 60)),
            ("Gemini 4 Argon (high) AI Studio (1M output)", True, ("high", 40)),
            ("DeepSeek V4 Pro (Non-reasoning)", False, ("none", 0)),
            ("Claude Opus 4.7 (Non-reasoning, High)", False, ("none", 0)),
            ("Claude Opus 4.7 (Non-reasoning, High)", True, ("none", 0)),
            ("Solar Pro 2 (Reasoning)", True, ("default", 35)),
            ("Mercury 2", True, ("default", 35)),
            ("Llama 4 Maverick", False, ("none", 0)),
            ("Gemini 2.5 Flash (Sep '25)", False, ("none", 0)),
            # Qwen's "Max" is part of the model name, not an effort.
            ("Qwen3.8 Max (0902)", True, ("default", 35)),
            ("Qwen3.7 Max", False, ("none", 0)),
            ("Qwen3 Max Thinking (Preview)", True, ("default", 35)),
            (None, True, ("default", 35)),
            (None, False, ("none", 0)),
        ]:
            with self.subTest(name=name, reasoning=reasoning):
                self.assertEqual(parser.parse_effort(name, reasoning), expected)

    def test_deduplicate_prefers_priced_first_party(self):
        def host(name, prices, cost=None, e2e=None):
            return {"label": f"Model {name}", "host": {"name": name},
                    "model": {"slug": "m", "creator": {"name": "Lab"}, "intelligenceIndex": 40},
                    "pricing": {"price1mInputTokens": prices[0], "price1mOutputTokens": prices[1],
                                "costPerTask": cost},
                    "performance": {"medianEndToEndResponseTimeSeconds": e2e}}

        for hosts, expected in [
            # Host-level cost and response time no longer matter: model-level data feeds the chart.
            ([host("Third", (0.75, 2.95), cost=1, e2e=5), host("Lab", (0.3, 1.2))], "Lab"),
            ([host("Lab", ("$undefined", 1.2)), host("Third", (0.75, 2.95))], "Third"),
            # A free endpoint must not hide a host charging for input, output or both.
            ([host("Lab", (0, 0), cost=1, e2e=5), host("Third", (0.18, 0.5))], "Third"),
            ([host("Lab", (0, 0)), host("Third", (0.18, 0))], "Third"),
            ([host("Lab", (0, 0)), host("Third", (0, 0.5))], "Third"),
            ([host("Lab", (0.18, 0)), host("Third", (0.18, 0.5))], "Lab"),
            ([host("Lab", (0, 0.5)), host("Third", (0.18, 0.5))], "Lab"),
            ([host("Lab", (0.18, None)), host("Third", (0.18, 0))], "Third"),
            ([host("Free", (0, 0), cost=0.1), host("Dear", (2, 8), cost=3),
              host("Cheap", (1, 4), cost=2), host("Unknown", (0.5, 1))], "Cheap"),
            # Zero price everywhere: the model is dropped later, as before.
            ([host("Lab", (0, 0)), host("Third", (0, 0))], "Lab"),
        ]:
            with self.subTest(expected=expected):
                [best] = parser.deduplicate_models(hosts)
                self.assertEqual(best["host"]["name"], expected)

    def test_partially_paid_endpoints_survive_refresh(self):
        for prices in [(0.05, 0), (0, 0.05)]:
            for minimal in [False, True]:
                for with_free_host in [False, True]:
                    with self.subTest(prices=prices, minimal=minimal, with_free_host=with_free_host), tempfile.TemporaryDirectory() as directory:
                        paid: dict = copy.deepcopy(ROW)
                        paid["model"]["creator"] = {"name": "Lab"}
                        paid["host"] = {"name": "Third"}
                        paid["pricing"].update(price1mInputTokens=prices[0], price1mOutputTokens=prices[1])
                        free = copy.deepcopy(paid)
                        free["host"] = {"name": "Lab"}
                        free["pricing"].update(price1mInputTokens=0, price1mOutputTokens=0)
                        rows = [free, paid] if with_free_host else [paid]
                        data = self.run_main(directory, stream("rows", rows),
                                             scores(scicode=0.5, terminalBench40=0.5), minimal)
                        self.assertEqual(len(data), 1)
                        self.assertEqual(data[0]["provider"], "Third")
                        self.assertEqual((data[0]["price_1m_input_tokens"], data[0]["price_1m_output_tokens"]), prices)

    def test_model_level_metadata_and_performance(self):
        row = copy.deepcopy(ROW)
        row["label"] = "Test model (high)"  # host label; AA's model name wins
        row["model"]["reasoningModel"] = True
        row["host"] = {"name": "Some Host"}
        row["performance"] = {"medianEndToEndResponseTimeSeconds": 10,
                              "medianOutputTokensPerSecond": 5,
                              "medianTimeToFirstTokenSeconds": 1}
        raw = scores(intelligenceIndexCostPerTask=3.25,
                     medianEndToEndResponseTimeSeconds=133.998,
                     medianOutputTokensPerSecond=80.5,
                     medianTimeToFirstTokenSeconds=2.5)
        # Later metadata must not erase values from an earlier array.
        raw += b"\n" + stream("models", [{"slug": "test", "name": None, "releaseSlug": "$undefined",
                                         "intelligenceIndexCostPerTask": None,
                                         "medianEndToEndResponseTimeSeconds": None}])
        model = parser.clean_model(row, parser.extract_model_indexes(raw))
        self.assertEqual({k: model[k] for k in [
            "family", "family_name", "lab", "lab_name", "released", "effort", "effort_order",
            "cost_per_task", "e2e_response_time_s", "output_tokens_per_second",
            "time_to_first_token_ms", "provider", "price_1m_input_tokens", "name",
        ]}, {
            "family": "test-family", "family_name": "Test Family", "lab": "test-lab",
            "lab_name": "Test Lab", "released": "2026-09-22", "effort": "xhigh", "effort_order": 50,
            "cost_per_task": 3.25, "e2e_response_time_s": 134.0, "output_tokens_per_second": 80.5,
            "time_to_first_token_ms": 2500.0, "provider": "Some Host", "price_1m_input_tokens": 1,
            "name": "Test model (high)",
        })
        # No model-level data: no host-level stand-ins; effort comes from the host label.
        model = parser.clean_model(row, {})
        for key in ["family", "family_name", "lab", "lab_name", "released", "cost_per_task",
                    "e2e_response_time_s", "output_tokens_per_second", "time_to_first_token_ms"]:
            self.assertIsNone(model[key], key)
        self.assertEqual((model["effort"], model["effort_order"]), ("high", 40))
        for bad in [None, "$undefined", -1, True, "1", float("inf"), float("nan")]:
            with self.subTest(bad=bad):
                raw = scores(intelligenceIndexCostPerTask=bad, medianEndToEndResponseTimeSeconds=bad,
                             medianOutputTokensPerSecond=bad, medianTimeToFirstTokenSeconds=bad)
                model = parser.clean_model(row, parser.extract_model_indexes(raw))
                for key in ["cost_per_task", "e2e_response_time_s", "output_tokens_per_second",
                            "time_to_first_token_ms"]:
                    self.assertIsNone(model[key], key)

    def test_release_metadata_validation(self):
        nav = {"releases": [{"slug": "fam", "name": "$undefined", "releaseDate": "Sep 2026",
                             "creator": "$c:props:creator"}],
               "models": [{"slug": "a", "name": "A (low)", "releaseSlug": "fam"},
                          {"slug": "b", "name": "A (high)", "releaseSlug": "fam"},
                          {"slug": "c", "name": "C", "releaseSlug": "unknown"}]}
        indexes = parser.extract_model_indexes(stream("modelsAndReleases", nav))
        a, b, c = (parser.clean_model({"model": {"slug": s}}, indexes) for s in "abc")
        self.assertEqual((a["family"], b["family"]), ("fam", "fam"))
        self.assertEqual((a["effort"], b["effort"]), ("low", "high"))
        for key in ["family_name", "lab", "lab_name", "released"]:
            self.assertIsNone(a[key], key)
        # A release missing from the navigation leaves the family unknown.
        self.assertIsNone(c["family"])

    def test_livebench_fixture_and_compatibility(self):
        indexes = parser.parse_livebench(*LIVEBENCH_INPUT)
        self.assertEqual(set(indexes), {v[0] for v in parser.LIVEBENCH_MODELS.values()})
        self.assertNotIn("claude-fable-5-1", indexes)
        self.assertNotIn("glm-5-3", indexes)
        row = copy.deepcopy(ROW)
        row["model"]["slug"] = "gpt-6-astra"
        aa = {"gpt-6-astra": {"scicode": 0.7, "terminalBench40": 0.5}}
        before = parser.clean_model(row, aa)
        after = parser.clean_model(row, aa, indexes)
        self.assertAlmostEqual(after["livebench_coding"], (80.435 + 80.282) / 2)
        self.assertAlmostEqual(after["livebench_agentic_coding"], (63.636 + 43.333 + 65) / 3)
        for key in before:
            if not key.startswith("livebench"):
                self.assertEqual(before[key], after[key], key)
        for slug in ["gpt-6-astra-high", "gpt-6-astra-medium", "gpt-6-astra-2027", "unknown"]:
            row["model"]["slug"] = slug
            self.assertIsNone(parser.clean_model(row, aa, indexes)["livebench_coding"])

    def test_livebench_cells_and_duplicates(self):
        header = b"model,code_generation,code_completion,javascript,typescript,python\n"
        for cells, expected in [("0,0,0,0,0", (0, 0, 2, 3)),
                                ("100,N/A,0,-,60", (100, 30, 1, 2)),
                                (",N/A,-,,", (None, None, 0, 0))]:
            with self.subTest(cells=cells):
                raw = header + ("gpt-6-astra-max," + cells + "\n").encode()
                result = parser.parse_livebench(raw, *LIVEBENCH_INPUT[1:])["gpt-6-astra"]
                self.assertEqual(result["livebench_coding"], expected[0])
                self.assertEqual(result["livebench_agentic_coding"], expected[1])
                counts = result["livebench"]["subtasks"]
                self.assertEqual(counts["livebench_coding"], {"completed": expected[2], "expected": 2})
                self.assertEqual(counts["livebench_agentic_coding"], {"completed": expected[3], "expected": 3})
        valid_row = b"gpt-6-astra-max,0,0,0,0,0\n"
        self.assertEqual(len(parser.parse_livebench(header + valid_row * 2, *LIVEBENCH_INPUT[1:])), 1)
        invalid = [header + valid_row + b"gpt-6-astra-max,1,0,0,0,0\n",
                   b"model,code_generation\ngpt-6-astra-max,1\n",
                   header + b"gpt-6-astra-max,0,0,0\n",
                   header + b"gpt-6-astra-max,0,0,0,0,0,extra\n"]
        for value in ["nan", "inf", "-inf", "101", "-1"]:
            invalid.append(header + f"gpt-6-astra-max,{value},0,0,0,0\n".encode())
        for raw in invalid:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parser.parse_livebench(raw, *LIVEBENCH_INPUT[1:])
        with patch.dict(parser.LIVEBENCH_MODELS, {"gpt-5.6-sol-max": ("gpt-6-astra", "max", None)}), self.assertRaisesRegex(ValueError, "conflicting LiveBench mappings"):
            parser.parse_livebench(*LIVEBENCH_INPUT)

    def test_livebench_unknown_source_effort_and_revision(self):
        header = b"model,code_generation,code_completion,javascript,typescript,python\n"
        for source_id in ["gpt-6-astra-high", "gpt-6-astra-2027-max", "deepseek-v4-flash-0731"]:
            with self.subTest(source_id=source_id):
                raw = header + f"{source_id},1,2,3,4,5\n".encode()
                self.assertEqual(parser.parse_livebench(raw, *LIVEBENCH_INPUT[1:]), {})

    def test_livebench_zero_scores_survive_refresh(self):
        raw = b"model,code_generation,code_completion,javascript,typescript,python\ngpt-6-astra-max,0,0,0,0,0\n"
        with tempfile.TemporaryDirectory() as directory:
            data = self.run_main(directory, stream("rows", [ROW]), scores(scicode=0, terminalBench40=0),
                                 livebench=(raw, *LIVEBENCH_INPUT[1:]))
            self.assertEqual(data[0]["livebench_coding"], 0)
            self.assertEqual(data[0]["livebench_agentic_coding"], 0)

    def test_livebench_metadata_and_schema(self):
        for key, value in [("release", "old"), ("commit", "main"),
                           ("retrieved_at", "not a date"), ("retrieved_at", "2026-09-18")]:
            provenance = {**LIVEBENCH_INPUT[2], key: value}
            with self.subTest(key=key), self.assertRaises(ValueError):
                parser.parse_livebench(*LIVEBENCH_INPUT[:2], provenance)
        with self.assertRaises(ValueError):
            parser.parse_livebench(LIVEBENCH_INPUT[0], {"Coding": []}, LIVEBENCH_INPUT[2])

    def test_livebench_full_minimal_output(self):
        for minimal in [False, True]:
            with self.subTest(minimal=minimal), tempfile.TemporaryDirectory() as directory:
                data = self.run_main(directory, stream("rows", [ROW]),
                                     scores(scicode=0.5, terminalBench40=0.5), minimal)
                self.assertEqual(data[0]["e2e_response_time_s"], 60)
                self.assertGreater(data[0]["livebench_coding"], 0)
                meta = data[0]["livebench"]
                self.assertEqual(meta["source_model"], "gpt-6-astra-max")
                self.assertEqual(meta["commit"], LIVEBENCH_INPUT[2]["commit"])
                self.assertEqual(meta["reasoning_effort"], "max")
                self.assertIsNone(meta["agent"])
                self.assertIsNone(meta["model_revision"])

    def test_livebench_failed_refresh_preserves_output(self):
        header = b"model,code_generation,code_completion,javascript,typescript,python\n"
        cases = [b"wrong header", header + b"unknown,1,2,3,4,5\n",
                 header + b"gpt-6-astra-max,,,1,2,3\n",
                 header + b"gpt-6-astra-max,1,2,,,\n"]
        valid = scores(scicode=0.5, terminalBench40=0.5)
        for raw in cases:
            with self.subTest(raw=raw), tempfile.TemporaryDirectory() as directory:
                with self.assertRaises(SystemExit):
                    self.run_main(directory, stream("rows", [ROW]), valid,
                                  livebench=(raw, *LIVEBENCH_INPUT[1:]))
                self.assertEqual((Path(directory) / "output.json").read_bytes(), b"previous dataset\n")
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(SystemExit):
                self.run_main(directory, stream("rows", [ROW]), valid, livebench=URLError("offline"))
            self.assertEqual((Path(directory) / "output.json").read_bytes(), b"previous dataset\n")

    def test_livebench_fetch_uses_official_archive(self):
        responses = [LIVEBENCH_INPUT[0], json.dumps(LIVEBENCH_INPUT[1]).encode()]
        with patch.object(parser, "urlopen", side_effect=[io.BytesIO(r) for r in responses]) as download:
            raw, categories, provenance = parser.fetch_livebench()
        self.assertEqual(raw, LIVEBENCH_INPUT[0])
        self.assertEqual(categories, LIVEBENCH_INPUT[1])
        self.assertIsNone(provenance["commit"])
        self.assertEqual([call.args[0].full_url for call in download.call_args_list], [
            "https://livebench.ai/v1/table_2026_06_25.csv",
            "https://livebench.ai/v1/categories_2026_06_25.json",
        ])
        for call in download.call_args_list:
            self.assertNotIn("rsc", call.args[0].headers)
        indexes = parser.parse_livebench(raw, categories, provenance)
        meta = indexes["gpt-6-astra"]["livebench"]
        self.assertEqual(meta["source_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(meta["categories_sha256"], provenance["categories_sha256"])
        for field in ("source_sha256", "categories_sha256", "source_url", "categories_url"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                parser.parse_livebench(raw, categories, {**provenance, field: "wrong"})

    def test_livebench_offline_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            row = copy.deepcopy(ROW)
            row["model"]["slug"] = "gpt-6-astra"
            (root / "aa.txt").write_bytes(stream("rows", [row]))
            (root / "scores.txt").write_bytes(scores("gpt-6-astra", scicode=0.5, terminalBench40=0.5))
            args = ["parser", "--file", str(root / "aa.txt"), "--models-file", str(root / "scores.txt"),
                    "--livebench-file", str(FIXTURES / "livebench.csv"),
                    "--livebench-categories-file", str(FIXTURES / "livebench-categories.json"),
                    "--livebench-metadata-file", str(FIXTURES / "livebench-metadata.json"),
                    "--out", str(root / "out.json"), "--minimal"]
            with patch("sys.argv", args), patch.object(parser, "urlopen", side_effect=AssertionError("network")), contextlib.redirect_stdout(io.StringIO()):
                parser.main()
            self.assertEqual(json.loads((root / "out.json").read_text())[0]["livebench"]["source_model"], "gpt-6-astra-max")


if __name__ == "__main__":
    unittest.main()
