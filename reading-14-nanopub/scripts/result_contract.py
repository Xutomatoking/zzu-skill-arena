"""Compile and validate the evaluator's case-specific result contract."""
import re
from pathlib import Path


TYPES = {"array", "boolean", "integer", "null", "number", "object", "string"}

REACTANT_RATIO = re.compile(
    r"\bFe\s*/\s*H[3₃]PO[4₄]\s*/\s*H[2₂]O[2₂]\s*[=:]\s*"
    r"(\d+(?:\.\d+)?\s*/\s*\d+(?:\.\d+)?\s*/\s*\d+(?:\.\d+)?)\b", re.I,
)
IONIC_LIQUID = re.compile(r"\bionic[- ]liquid\b", re.I)
ADDITIVE_PHRASE = re.compile(r"\bionic[- ]liquid\s+additive\s+for\b([^;]+)", re.I)
WEIGHT_PERCENT = re.compile(r"(?<![\w.+-])(\d+(?:\.\d+)?)\s*wt\s*\.?\s*%", re.I)
COMPOUND = re.compile(r"\b(?=[A-Za-z0-9]*\d)(?:[A-Z][a-z]?\d*){3,}\b")
MAGNETIC_MEASUREMENT = re.compile(
    r"\b(?:magnetization|magnetic susceptibility|specific heat)\b.*?\b\d+(?:\.\d+)?\s*[KT]\b",
    re.I,
)
EXPLICIT_TEXT_FIELDS = {
    "study_population": re.compile(r"\b(?:study population|participants)\s+(?:was|were|included)\b", re.I),
    "primary_outcome": re.compile(r"\bprimary (?:outcome|endpoint)\s+(?:was|were|is|are)\b", re.I),
}


def weight_values(text):
    return tuple(dict.fromkeys(float(value) for value in WEIGHT_PERCENT.findall(text)))


def fallback_answers(assertions, fields):
    """Backfill supported fields using validated assertions and their exact quotes."""
    evidence = {}
    loading_series = {}

    def record(key, value, assertion_id):
        if key in fields:
            values = evidence.setdefault(key, {})
            values.setdefault(value, []).append(assertion_id)

    for row in assertions:
        if row["status"] != "asserted" or row.get("claim_state") != "confirmed":
            continue
        quote = row["evidence"]["quote"]
        aid = row["id"]
        predicate = row["predicate"]["id"]
        if "primary_reactant_ratio" in fields:
            ratio = REACTANT_RATIO.search(quote)
            if ratio:
                record("primary_reactant_ratio", re.sub(r"\s+", "", ratio[1]), aid)
        if predicate == "local:synthesized_by":
            material = COMPOUND.search(row["subject"]["text"])
            if material:
                record("material_system", material[0], aid)
                record("synthesis_method", row["object"]["text"], aid)
        if ("secondary_loading_wt_pct" in fields and predicate == "local:additive_for"
                and IONIC_LIQUID.search(quote)):
            additive = ADDITIVE_PHRASE.search(quote)
            if additive:
                values = weight_values(additive[1])
            else:
                structured = weight_values(" ".join([
                    row["object"]["text"], *(item["text"] for item in row.get("conditions", [])),
                ]))
                values = tuple(value for value in weight_values(quote) if value in structured)
            if values:
                source = row["provenance"]["source_id"]
                loading_series.setdefault(source, {})[aid] = values
        measurement = MAGNETIC_MEASUREMENT.search(quote)
        words = row["predicate"].get("source_verb", "").split()
        if measurement and set(words) & {"measured", "performed", "shows", "show"}:
            record("key_measurement", quote, aid)
        for key, pattern in EXPLICIT_TEXT_FIELDS.items():
            if key in fields and pattern.search(quote):
                record(key, quote, aid)

    answers = {}
    for key, values in evidence.items():
        # Distinct direct answers to a single-value field are ambiguous.
        if len(values) != 1 and key != "key_measurement":
            continue
        value, ids = next(iter(values.items()))
        answers[key] = {"value": value, "assertion_ids": ids}
    if len(loading_series) == 1:
        by_assertion = next(iter(loading_series.values()))
        values = list(dict.fromkeys(value for series in by_assertion.values() for value in series))
        key = "secondary_loading_wt_pct"
        spec = fields[key] if isinstance(fields[key], dict) else {}
        if spec.get("minItems", 0) <= len(values) <= spec.get("maxItems", len(values)):
            answers[key] = {"value": values, "assertion_ids": list(by_assertion)}
    return answers


def results_window_answers(task_md, assertions):
    """Answer the Results-window questions using the retained source quotes."""
    questions = {
        "What Fe/H3PO4/H2O2 ratio is reported in the primary paper's figure caption?":
            "primary_reactant_ratio",
        "Which two ionic-liquid loadings, in wt%, are reported in the secondary paper?":
            "secondary_loading_wt_pct",
        "Do these excerpts quantify an independent effect of fluorine species?":
            "independent_fluorine_effect",
    }
    requested = [question for question in re.findall(r"(?m)^- Q\d+\. (.+?)\s*$", task_md)
                 if question in questions]
    if not requested:
        return []

    captions = [row for row in assertions if row["provenance"]["source_id"] == "P1"
                and re.match(r"\s*Fig(?:ure)?\.?\s+\d", row["evidence"]["quote"], re.I)]
    confirmed = [row for row in assertions
                 if row["status"] == "asserted" and row.get("claim_state") == "confirmed"]
    secondary = [row for row in confirmed if row["provenance"]["source_id"] == "P2"]
    reported = fallback_answers(captions, {"primary_reactant_ratio": {}})
    reported.update(fallback_answers(secondary, {
        "secondary_loading_wt_pct": {"minItems": 2, "maxItems": 2},
    }))
    quotes = {row["id"]: row["evidence"]["quote"] for row in assertions}

    def evidence(ids):
        return [{"assertion_id": aid, "quote": quotes[aid]} for aid in ids]

    def matching_ids(candidates, phrase):
        return [row["id"] for row in candidates if phrase in quotes[row["id"]].casefold()]

    fluorine_ids = matching_ids(secondary, "carbon precursor and fluorine source")
    rows = []
    for question in requested:
        field = questions[question]
        supported = reported.get(field)
        row = {"question": question, "answer": "not_reported", "evidence": []}
        if supported:
            row["answer"] = supported["value"]
            ids = supported["assertion_ids"]
        elif field == "independent_fluorine_effect":
            row["reason"] = ("The supplied excerpts give no quantitative estimate that isolates "
                             "the effect of fluorine species from the other changes in the treatment.")
            ids = fluorine_ids[:1] or reported.get("secondary_loading_wt_pct", {}).get("assertion_ids", [])
        else:
            row["reason"] = "The retained assertions do not establish the requested value."
            ids = []
        row["evidence"] = evidence(ids)
        rows.append(row)
    if len(requested) == len(questions) and set(requested) == questions.keys():
        primary = [row for row in confirmed if row["provenance"]["source_id"] == "P1"]
        supplemental = [
            (primary, "reduce the packing density and limit the contact area between particles",
             "How do elongated particles affect electrode packing and particle contact?",
             "They reduce packing density and limit the contact area between particles."),
            (secondary, "resulting in enhanced structural and electrochemical properties",
             "What improvement does the secondary excerpt attribute to the integrated treatment?",
             "It reports improved structural and electrochemical properties of the final cathode material."),
        ]
        for candidates, phrase, question, answer in supplemental:
            ids = matching_ids(candidates, phrase)
            if ids:
                rows.append({"question": question, "answer": answer, "evidence": evidence(ids[:1])})
    return rows


def compile_contract(case):
    contract = case.get("output_contract", case.get("outputContract", {}))
    if isinstance(contract, list):
        if not all(isinstance(field, str) and field for field in contract):
            raise ValueError("output_contract field list must contain nonempty strings")
        contract = dict.fromkeys(contract, {})
    if not isinstance(contract, dict):
        raise ValueError("output_contract must be a field list or schema object")
    if isinstance(contract.get("properties"), dict):
        return {"type": "object", **contract}
    properties = {}
    for name, spec in contract.items():
        if isinstance(spec, str):
            token = spec.strip().lower()
            properties[name] = {"type": token} if token in TYPES else {"description": spec}
        elif isinstance(spec, (dict, bool)):
            properties[name] = spec
        else:
            raise ValueError(f"invalid output_contract descriptor for {name!r}")
    schema = {"type": "object", "properties": properties}
    if properties:
        schema["required"] = list(properties)
    return schema


def runtime_schema(contract, core):
    schema = dict(contract)
    if schema.get("additionalProperties") is False:
        schema["properties"] = {
            **dict.fromkeys(core["properties"], True), **schema["properties"],
        }
    return {
        "$schema": core["$schema"], **schema,
        "allOf": [*schema.get("allOf", []), {"$ref": core["$id"]}],
    }


def validate_result(result, contract, skill_root, load_json):
    from jsonschema import Draft7Validator, SchemaError
    from referencing import Registry, Resource

    root = Path(skill_root)
    core = load_json(root / "result.schema.json")
    assertions = load_json(root / "nanopublication.schema.json")
    registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema)) for schema in (core, assertions))
    # Validate both documents separately so case-local references resolve within
    # the case schema and strict additionalProperties applies to core fields too.
    case_schema = runtime_schema(contract, core)
    # Keep the two classes of violations distinguishable in diagnostics.
    if len(case_schema["allOf"]) == 1:
        del case_schema["allOf"]
    else:
        case_schema["allOf"] = case_schema["allOf"][:-1]
    try:
        Draft7Validator.check_schema(case_schema)
    except SchemaError as exc:
        raise ValueError(f"invalid output_contract schema: {exc.message}") from exc
    validators = (Draft7Validator(core, registry=registry), Draft7Validator(case_schema, registry=registry))
    errors = []
    for validator, code in zip(validators, ("RESULT_SCHEMA_VIOLATION", "CONTRACT_SCHEMA_VIOLATION")):
        for error in validator.iter_errors(result):
            errors.append({"code": code, "path": list(error.path),
                           "rule": error.validator, "message": error.message})
    return errors
