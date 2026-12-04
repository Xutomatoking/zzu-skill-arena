"""Export validated assertions as publication bundles and readable Markdown."""
from __future__ import annotations

import hashlib
import json
import unicodedata


def stable_id(kind, value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return f"urn:nanopub:{kind}:{hashlib.sha256(encoded).hexdigest()}"


def normalize_terms(assertion, source, case_id):
    scope = source.get("doi") or [case_id, source.get("source_id")]
    for key in ("subject", "object"):
        term = assertion.get(key)
        if not isinstance(term, dict) or not isinstance(term.get("text"), str):
            continue
        label = term.get("normalized") or term["text"]
        if not isinstance(label, str):
            continue
        # Case can distinguish chemical symbols and sample names.
        normalized = " ".join(unicodedata.normalize("NFC", label).split())
        term["normalized"] = normalized
        term["entity_id"] = term.get("entity_iri") or stable_id("entity", [scope, normalized])


def claim_state(assertion):
    # A modal negative is still tentative. Retain negative polarity separately.
    if assertion.get("modality") in ("suggestive", "hypothetical"):
        return "hypothesis"
    if assertion.get("polarity") == "negative":
        return "negated"
    return "confirmed"


def bundle(row, case_id):
    evidence = row["evidence"]
    statement = {key: row[key] for key in
                 ("subject", "predicate", "object", "claim_state", "polarity", "modality",
                  "conditions", "measurement", "confidence_basis") if key in row}
    provenance = {
        **row["provenance"],
        **{key: evidence.get(key) for key in
           ("paragraph_id", "quote", "view", "page", "section", "locator", "text_sha256")},
        "char_start": evidence["quote_start"],
        "char_end": evidence["quote_end"],
    }
    # Use the stable relation ID for controlled predicates and preserve the
    # source phrase as the meaning-bearing relation for the local fallback.
    relation = statement["predicate"]
    statement["predicate_id"] = (stable_id("predicate", relation["source_verb"].casefold())
                                 if relation.get("unmapped") else relation["id"])
    identifier = stable_id("publication", [statement, provenance, row["status"]])
    return {
        "id": identifier,
        "assertion": statement,
        "provenance": provenance,
        "publication_info": {
            "case_id": case_id, "assertion_id": row["id"],
            "generator": "nanopublication-builder", "format_version": "1.0",
            "evidence_status": row["status"], "publication_status": "draft",
            **({"needs_review": True} if row.get("needs_review") is True else {}),
        },
    }


def as_jsonld(entries):
    """Represent propositions as RDF statements so their stance stays attached."""
    context = {
        "np": "http://www.nanopub.org/nschema#",
        "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
        "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
        "prov": "http://www.w3.org/ns/prov#",
        "obo": "http://purl.obolibrary.org/obo/",
        "sio": "http://semanticscience.org/resource/",
        "local": {"@id": "urn:nanopub:predicate:local:", "@prefix": True},
        "npb": {"@id": "urn:nanopub:builder:", "@prefix": True},
    }
    graphs = []
    for entry in entries:
        base = entry["id"]
        a, p, info = (entry[key] for key in ("assertion", "provenance", "publication_info"))
        head, assertion, provenance, pubinfo = (base + "#" + name for name in
                                                ("head", "assertion", "provenance", "pubinfo"))
        relation = a["predicate_id"]
        namespace, _, local_id = relation.partition(":")
        if namespace in ("RO", "BFO", "GO", "SIO"):
            prefix = "sio" if namespace == "SIO" else "obo"
            relation = f"{prefix}:{namespace}_{local_id}"
        statement = {
            "@id": base + "#claim",
            "@type": "rdf:Statement",
            "rdf:subject": {"@id": a["subject"]["entity_id"], "rdfs:label": a["subject"]["text"]},
            "rdf:predicate": {"@id": relation, "rdfs:label":
                              a["predicate"].get("source_verb") or a["predicate"]["label"]},
            "rdf:object": {"@id": a["object"]["entity_id"], "rdfs:label": a["object"]["text"]},
            "npb:claim_state": a["claim_state"],
            "npb:details": {"@type": "@json", "@value": a},
        }
        origin = {"@id": assertion, "prov:wasDerivedFrom": {"@id": base + "#evidence"},
                  "npb:source": {"@type": "@json", "@value": p}}
        evidence = {"@id": base + "#evidence",
                    **{f"npb:{key}": p[key] for key in ("paragraph_id", "char_start", "char_end", "quote")}}
        graphs.extend((
            {"@id": head, "@graph": [{"@id": base, "@type": "np:Nanopublication",
              "np:hasAssertion": {"@id": assertion},
              "np:hasProvenance": {"@id": provenance},
              "np:hasPublicationInfo": {"@id": pubinfo}}]},
            {"@id": assertion, "@graph": [statement]},
            {"@id": provenance, "@graph": [origin, evidence]},
            {"@id": pubinfo, "@graph": [{"@id": base,
             **{f"npb:{key}": value for key, value in info.items()}}]},
        ))
    return {"@context": context, "@graph": graphs}


def export(result, output, write_json):
    entries = [bundle(row, result["case_id"]) for row in result["assertions"]
               if row["status"] in ("asserted", "conflict")]
    write_json(output / "nanopub.json",
               {"case_id": result["case_id"], "status": result["status"], "nanopublications": entries})
    write_json(output / "nanopub.jsonld", as_jsonld(entries))
    lines = ["# 科研断言", "", f"案例 `{result['case_id']}` · 状态 `{result['status']}`", ""]
    for entry in entries:
        a, p, info = (entry[key] for key in ("assertion", "provenance", "publication_info"))
        predicate = a["predicate"].get("source_verb") or a["predicate"]["label"]
        lines += [
            f"## {info['assertion_id']} · {a['claim_state']}", "",
            f"**{a['subject']['text']}** → **{predicate}** → **{a['object']['text']}**", "",
        ]
        if a.get("conditions"):
            lines += ["条件 " + "；".join(item["text"] for item in a["conditions"]), ""]
        if info.get("needs_review"):
            lines += ["待复核", ""]
        location = f"{p['view']} · {p['paragraph_id']} [{p['char_start']}:{p['char_end']}]"
        if p["page"]:
            location += f" · PDF 第 {p['page']} 页"
        if p["doi"]:
            location += f" · DOI {p['doi']}"
        lines += [location, "", *("> " + line for line in p["quote"].splitlines()), ""]
    for issue in result["limitations"]:
        lines.append(f"- {issue}")
    for item in result["coverage"]:
        if item["status"] != "answered":
            lines.append(f"- {item['question_id']} · {item.get('note') or item.get('reason_code')}")
    (output / "assertions.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
