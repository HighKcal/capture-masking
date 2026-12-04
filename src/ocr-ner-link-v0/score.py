"""Occurrence and pixel scoring for saved OCR-LINK01 predictions."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
FIXTURES = HERE.parent / "ocr-fixtures-v0"
TYPES = ("NAME", "PHONE", "EMAIL", "ACCOUNT_ID")

_spec = importlib.util.spec_from_file_location(
    "_ocr_comparison_analysis", HERE.parent / "ocr-comparison-v0" / "analyze.py"
)
_analysis = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_analysis)


def _index(items):
    by_id = {item["id"]: item for item in items}
    if len(by_id) != len(items):
        raise ValueError("duplicate score input ID")
    return by_id


def _signature(candidate, blocks):
    if candidate["type"] not in TYPES or not candidate["segments"]:
        raise ValueError("invalid score candidate type or empty segments")
    result = []
    seen = set()
    for segment in candidate["segments"]:
        bid, start, end, text = (segment[key] for key in ("block_id", "start", "end", "text"))
        if (
            bid not in blocks
            or type(start) is not int
            or type(end) is not int
            or not 0 <= start < end <= len(blocks[bid]["text"])
            or blocks[bid]["text"][start:end] != text
            or not text.strip()
            or any((bid, cp) in seen for cp in range(start, end))
        ):
            raise ValueError("invalid score code-point slice")
        seen.update((bid, cp) for cp in range(start, end))
        result.append((bid, start, end, text))
    return candidate["type"], tuple(result)


def _unstable_indices(group):
    """Find gold indices with different partners on equally optimal edit paths."""
    gold, pred = group["gold_compact"], group["predicted_compact"]
    if gold == pred or not gold or not pred:
        return set()
    n, m = len(gold), len(pred)
    suffix = [[0] * (m + 1) for _ in range(n + 1)]
    suffix[n] = list(range(m, -1, -1))
    for i in range(n - 1, -1, -1):
        suffix[i][m] = n - i
        for j in range(m - 1, -1, -1):
            suffix[i][j] = min(
                1 + suffix[i + 1][j],
                1 + suffix[i][j + 1],
                (gold[i] != pred[j]) + suffix[i + 1][j + 1],
            )
    possible = [set() for _ in gold]
    reachable = {0}
    for i in range(n):
        next_row = set()
        for j in range(m + 1):
            if j not in reachable:
                continue
            current = suffix[i][j]
            if current == 1 + suffix[i + 1][j]:
                possible[i].add(None)
                next_row.add(j)
            if j < m and current == (gold[i] != pred[j]) + suffix[i + 1][j + 1]:
                possible[i].add(j)
                next_row.add(j + 1)
            if j < m and current == 1 + suffix[i][j + 1]:
                reachable.add(j + 1)
        reachable = next_row
    return {i for i, partners in enumerate(possible) if len(partners) > 1}


def _refs(segment):
    return tuple(
        (segment["block_id"], segment["start"] + offset)
        for offset, char in enumerate(segment["text"])
        if not char.isspace()
    )


def _part(segment, groups, unstable, intersections):
    evidence = _analysis.segment_evidence(segment, groups)
    group = next(group for group in groups if group["id"] == evidence["component_id"])
    bid = segment["block_id"]
    gold_refs = set(_refs(segment))
    aligned = []
    ambiguous = False
    unresolved_geometry = False
    substitutions = 0
    for index, ref in enumerate(group["_gold"]["compact_refs"]):
        if ref not in gold_refs:
            continue
        ambiguous |= index in unstable[group["id"]]
        partner = group["_mapping"].get(index)
        if partner is None:
            continue
        ocr_ref = group["_pred"]["compact_refs"][partner]
        if (bid, ocr_ref[0]) not in intersections:
            unresolved_geometry = True
            continue
        aligned.append(ocr_ref)
        substitutions += group["gold_compact"][index] != group["predicted_compact"][partner]
    evidence.update(
        aligned_refs=[list(ref) for ref in aligned],
        aligned_substitutions=substitutions,
        alignment_ambiguous=ambiguous,
        unresolved_geometry=unresolved_geometry,
        expected_codepoints=len(gold_refs),
    )
    return evidence


def _pair(parts, candidate):
    expected = [tuple(map(tuple, part["aligned_refs"])) for part in parts]
    observed = [_refs(segment) for segment in candidate["segments"]]
    expected_set = {ref for refs in expected for ref in refs}
    observed_set = {ref for refs in observed for ref in refs}
    shared = len(expected_set & observed_set)
    if not shared:
        return None
    exact = (
        expected == observed
        and all(
            not part["alignment_ambiguous"]
            and not part["unresolved_geometry"]
            and not part["aligned_substitutions"]
            and len(refs) == part["expected_codepoints"]
            and part["segment"]["text"] == segment["text"]
            for part, refs, segment in zip(parts, expected, candidate["segments"])
        )
    )
    expected_count = sum(part["expected_codepoints"] for part in parts)
    return dict(
        match="exact" if exact else "partial",
        shared_aligned_codepoints=shared,
        expected_codepoints=expected_count,
        candidate_codepoints=len(observed_set),
    )


def _assign(occurrences, predictions, parts):
    """Maximum cardinality exact matching, then maximum cardinality partial matching."""
    pairs = {}
    for occ in occurrences:
        for pred in predictions:
            if occ["type"] == pred["type"]:
                evidence = _pair(parts[occ["id"]], pred)
                if evidence:
                    pairs[occ["id"], pred["id"]] = evidence
    selected = {}
    claimed = set()
    for kind in ("exact", "partial"):
        preferences = {}
        for (oid, pid), pair in pairs.items():
            if oid not in selected and pid not in claimed and pair["match"] == kind:
                preferences.setdefault(oid, []).append(pid)
        for oid, choices in preferences.items():
            choices.sort(key=lambda pid: (
                -pairs[oid, pid]["shared_aligned_codepoints"],
                pairs[oid, pid]["candidate_codepoints"],
                pid,
            ))
        owner = {}

        def assign(oid, visited):
            for pid in preferences[oid]:
                if pid in visited:
                    continue
                visited.add(pid)
                if pid not in owner or assign(owner[pid], visited):
                    owner[pid] = oid
                    return True
            return False

        for oid in preferences:
            assign(oid, set())
        selected.update({oid: pid for pid, oid in owner.items()})
        claimed.update(owner)
    return selected, pairs


def _counts(occurrences, predictions, selected, pairs):
    result = {}
    for kind in TYPES:
        gold = sum(o["type"] == kind for o in occurrences)
        predicted = sum(p["type"] == kind for p in predictions)
        kinds = [
            pairs[o["id"], selected[o["id"]]]["match"]
            for o in occurrences
            if o["type"] == kind and o["id"] in selected
        ]
        tp = kinds.count("exact")
        result[kind] = dict(tp=tp, fp=predicted - tp, fn=gold - tp,
                            partial=kinds.count("partial"), gold=gold, predicted=predicted)
    return result


def _diagnostic(detection, occurrences, blocks):
    predictions = detection["configs"]["FULL"]
    _index(predictions)
    for pred in predictions:
        _signature(pred, blocks)
    parts = {
        occ["id"]: [
            dict(segment=s, aligned_refs=_refs(s), alignment_ambiguous=False,
                 unresolved_geometry=False, aligned_substitutions=0, expected_codepoints=len(_refs(s)))
            for s in occ["segments"]
        ]
        for occ in occurrences
    }
    selected, pairs = _assign(occurrences, predictions, parts)
    return dict(
        status=detection["status"],
        config_statuses=detection["config_statuses"],
        type_counts=_counts(occurrences, predictions, selected, pairs),
        occurrences={
            o["id"]: dict(
                candidate_id=selected[o["id"]],
                **pairs[o["id"], selected[o["id"]]],
            ) if o["id"] in selected else dict(candidate_id=None, match="unmatched")
            for o in occurrences
        },
    )


def _cause(code, **evidence):
    return dict(code=code, **evidence)


def _ocr_text_status(parts, ocr, unassigned):
    if ocr["status"] in ("failure", "indeterminate") or any(
        p["alignment_ambiguous"] or p["unresolved_geometry"] for p in parts
    ):
        return "uncertain"
    if all(p["exact_strict"] for p in parts):
        return "exact"
    if any(u["location_status"] != "valid" for u in unassigned):
        return "uncertain"
    return "changed_or_omitted"


def _text_causes(occ, match, parts, ocr, detection, diagnostic, unassigned, groups):
    if match == "exact":
        return []
    causes = []
    if ocr["status"] in ("failure", "indeterminate"):
        causes.append(_cause("ocr_processing_unavailable", status=ocr["status"]))
    if any(p["alignment_ambiguous"] or p["unresolved_geometry"] for p in parts):
        causes.append(_cause("correspondence_unresolved", reason="edit_tie_or_indirect_location"))
    if any(not p["exact_no_whitespace"] for p in parts) and ocr["status"] not in ("failure", "indeterminate"):
        if any(u["location_status"] != "valid" for u in unassigned):
            causes.append(_cause("ocr_text_or_location_unresolved", reason="unlocated_ocr_text_exists"))
        elif any(p["alignment_ambiguous"] or p["unresolved_geometry"] for p in parts):
            causes.append(_cause("ocr_text_or_location_unresolved", reason="occurrence_alignment_unresolved"))
        else:
            causes.append(_cause(
                "ocr_character_error_or_omission",
                missing_codepoints=sum(p["missing_alignment_codepoints"] for p in parts),
                aligned_substitutions=sum(p["aligned_substitutions"] for p in parts),
                strictly_preserved_segments=sum(p["exact_strict"] for p in parts),
            ))
    units = {ref[0] for p in parts for ref in p["aligned_refs"]}
    block_ids = {s["block_id"] for s in occ["segments"]}
    group_ids = {p["component_id"] for p in parts}
    changed_context = any(
        len(g["unit_ids"]) != 1 or len(g["block_ids"]) != 1
        for g in groups if g["id"] in group_ids
    )
    if len(units) > 1 or len(block_ids) > 1:
        causes.append(_cause(
            "field_or_ocr_fragment_split",
            unit_ids=sorted(units), gold_block_ids=sorted(block_ids),
            gold_text_match=diagnostic["match"] if diagnostic else None,
        ))
    elif changed_context and diagnostic and diagnostic["match"] == "exact":
        causes.append(_cause("ocr_context_change_possible", component_ids=sorted(group_ids)))
    if any(p["exact_no_whitespace"] and not p["exact_strict"] for p in parts):
        causes.append(_cause("ocr_whitespace_or_boundary_difference"))

    if occ["type"] == "NAME":
        raw = [_pair(parts, candidate) for candidate in detection.get("raw_names", ())]
        audits = [
            dict(action=a["action"], reason=a["reason"], candidate_id=a["candidate"].get("id"))
            for a in detection.get("policy_audit", {}).get("N1", ())
            if a["action"] != "keep" and _pair(parts, a["candidate"])
        ]
        affected = units or {
            uid for g in groups if g["id"] in group_ids for uid in g["unit_ids"]
        }
        failed = sorted(uid for uid in affected if detection.get("block_statuses", {}).get(uid) == "failure")
        if failed:
            causes.append(_cause("model_stage_failure", unit_ids=failed))
        if any(pair and pair["match"] == "exact" for pair in raw):
            causes.append(_cause("name_postprocessing", raw_exact=True, audit=audits))
        elif any(raw):
            causes.append(_cause("model_boundary_difference", audit=audits))
        elif units and not failed:
            causes.append(_cause("model_no_aligned_candidate", unit_ids=sorted(units)))
        if detection["config_statuses"].get("N1") == "failure" and not failed:
            causes.append(_cause("name_stage_failure"))
    else:
        status = detection["config_statuses"].get("C1")
        if status == "failure":
            causes.append(_cause("contact_rule_stage_failure"))
        elif units:
            causes.append(_cause(
                "contact_rule_no_exact_candidate",
                outcome=match,
                gold_text_match=diagnostic["match"] if diagnostic else None,
                audit_attribution="not_available_without_block_id",
            ))
    if not causes:
        causes.append(_cause("unresolved"))
    return causes


def _load_foreground(relative, image_id, size):
    directory = (FIXTURES / "masks" / image_id).resolve()
    path = (FIXTURES / relative).resolve()
    if directory.parent != (FIXTURES / "masks").resolve() or path.parent != directory:
        raise ValueError("foreground mask must belong to the scored image")
    if not path.name.endswith("foreground.png"):
        raise ValueError("expected a foreground mask")
    with Image.open(path) as image:
        if image.mode != "L" or image.size != size:
            raise ValueError("invalid foreground raster dimensions or mode")
        samples = np.asarray(image)
    if np.any((samples != 0) & (samples != 255)):
        raise ValueError("foreground mask is not binary")
    return samples != 0


def _candidate_masks(linked_items, detector_items, units, size, mask):
    used_detector_ids = [item["detector_id"] for item in linked_items.values()]
    if len(set(used_detector_ids)) != len(used_detector_ids) or set(used_detector_ids) != set(detector_items):
        raise ValueError("linked and detection candidate IDs differ")
    union = np.zeros_like(mask)
    result = {}
    for pid, candidate in linked_items.items():
        prediction = detector_items[candidate["detector_id"]]
        if _signature(candidate, units) != _signature(prediction, units):
            raise ValueError("linked and detection candidate slices differ")
        source_ids = {s["block_id"] for s in prediction["segments"]}
        polygons = []
        seen = set()
        for region in candidate["regions"]:
            uid = region["unit_id"]
            if (
                uid not in source_ids
                or uid in seen
                or units[uid]["location_status"] != "valid"
                or region["polygons"] != units[uid]["polygons"]
                or region["unit_text"] != units[uid]["text"]
            ):
                raise ValueError("linked region does not match its OCR unit")
            seen.add(uid)
            polygons.extend(region["polygons"])
        expected = {
            uid for uid in source_ids
            if units[uid]["location_status"] == "valid" and units[uid]["polygons"]
        }
        if seen != expected:
            raise ValueError("linked candidate omitted a valid source region")
        area = _analysis.raster(polygons, size)
        result[pid] = area
        union |= area
    if not np.array_equal(union, mask):
        raise ValueError("applied mask differs from candidate polygon union")
    return result


def _name_pairs(occurrences, targets, selected, pairs, candidate_masks, linked_items):
    names = [o for o in occurrences if o["type"] == "NAME"]
    rows = []
    for index, first in enumerate(names):
        for second in names[index + 1:]:
            aid, bid = first["id"], second["id"]
            ap, bp = selected.get(aid), selected.get(bid)
            same_block = bool(
                {s["block_id"] for s in first["segments"]} & {s["block_id"] for s in second["segments"]}
            )
            same_text = [s["text"] for s in first["segments"]] == [s["text"] for s in second["segments"]]
            exact = all(pid and pairs[oid, pid]["match"] == "exact"
                        for oid, pid in ((aid, ap), (bid, bp)))
            a_regions = {r["unit_id"] for r in linked_items[ap]["regions"]} if ap else set()
            b_regions = {r["unit_id"] for r in linked_items[bp]["regions"]} if bp else set()
            shared = sorted(a_regions & b_regions)
            ab = int(np.count_nonzero(candidate_masks[ap] & targets[bid])) if ap else 0
            ba = int(np.count_nonzero(candidate_masks[bp] & targets[aid])) if bp else 0
            overlap = int(np.count_nonzero(candidate_masks[ap] & candidate_masks[bp])) if ap and bp else 0
            if not (same_block or same_text or shared or ab or ba or overlap):
                continue
            located = bool(ap and bp and candidate_masks[ap].any() and candidate_masks[bp].any())
            interacting = bool(shared or ab or ba or overlap)
            separate = bool(exact and located and not interacting)
            full = bool(separate and not (targets[aid] & ~candidate_masks[ap]).any()
                        and not (targets[bid] & ~candidate_masks[bp]).any())
            rows.append(dict(
                a=aid, b=bid, a_candidate_id=ap, b_candidate_id=bp,
                same_block=same_block, same_text=same_text,
                shared_unit_ids=shared, a_covers_b=ab, b_covers_a=ba, overlapping_pixels=overlap,
                separate=separate, separate_and_full=full,
                status="separate" if separate else "shared_or_cross_cover" if interacting
                else "insufficient_exact_located_candidates",
            ))
    return rows


def score_image(ocr, detection, linked, gold, mask, gold_diagnostic=None):
    """Score one synthetic image against its ocr-gold-v0 record, after prediction."""
    image_id, run_id = ocr["image_id"], ocr["run_id"]
    if (
        image_id != linked["image_id"] or image_id != gold["image_id"]
        or run_id != linked["ocr_run_id"]
        or detection["id"] != linked["case_id"]
        or (gold_diagnostic is not None and gold_diagnostic["id"] != f"gold:{image_id}")
    ):
        raise ValueError("score inputs belong to different images or OCR runs")
    for key in ("split", "family_id"):
        if key in gold and gold[key] != ocr["input"].get(key):
            raise ValueError(f"gold and OCR {key} differ")
    if linked.get("rejected_candidates"):
        raise ValueError("prediction contains quarantined linkage defects; scoring refused")
    size = (ocr["input"]["width"], ocr["input"]["height"])
    if not isinstance(mask, np.ndarray) or mask.dtype != np.bool_ or mask.shape != size[::-1]:
        raise ValueError("applied mask must be a boolean original-raster array")
    if tuple(gold["generation"]["output_size"]) != size:
        raise ValueError("gold and OCR image dimensions differ")
    blocks = _index(gold["blocks"])
    units = _index(ocr["units"])
    occurrences = gold["occurrences"]
    _index(occurrences)
    for occurrence in occurrences:
        _signature(occurrence, blocks)
    detector_items = _index(detection["configs"]["FULL"])
    predictions = _index(linked["candidates"])
    if any(pid != f"{linked['case_id']}:{item['detector_id']}" for pid, item in predictions.items()):
        raise ValueError("linked candidate ID does not contain its case and detector IDs")
    areas = _candidate_masks(predictions, detector_items, units, size, mask)
    groups, unassigned = _analysis.associate(ocr, gold["blocks"])
    unstable = {g["id"]: _unstable_indices(g) for g in groups}
    intersections = set()
    for group in groups:
        unit_masks = {
            uid: _analysis.raster(units[uid]["polygons"], size) for uid in group["unit_ids"]
        }
        for bid in group["block_ids"]:
            block_mask = _analysis.raster([_analysis.boxpoly(blocks[bid]["bbox"])], size)
            intersections.update((bid, uid) for uid, area in unit_masks.items() if (area & block_mask).any())
    parts = {
        o["id"]: [_part(s, groups, unstable, intersections) for s in o["segments"]]
        for o in occurrences
    }
    selected, pairs = _assign(occurrences, list(predictions.values()), parts)
    selected_by_prediction = {pid: oid for oid, pid in selected.items()}
    diagnostic = _diagnostic(gold_diagnostic, occurrences, blocks) if gold_diagnostic is not None else None

    text = _load_foreground(gold["masks"]["text_foreground"], image_id, size)
    gold_union = _load_foreground(gold["masks"]["pii_foreground"], image_id, size)
    target_union = np.zeros_like(mask)
    targets = {}
    occ_rows = []
    for occ in occurrences:
        oid = occ["id"]
        target = _load_foreground(occ["foreground_mask"], image_id, size)
        if not target.any() or int(target.sum()) != occ["foreground_pixels"]:
            raise ValueError("occurrence foreground count differs from the gold record")
        targets[oid] = target
        target_union |= target
        pid = selected.get(oid)
        evidence = pairs.get((oid, pid), dict(match="unmatched"))
        match = evidence["match"]
        gold_text = diagnostic["occurrences"][oid] if diagnostic else None
        causes = _text_causes(occ, match, parts[oid], ocr, detection, gold_text, unassigned, groups)
        chosen_area = areas[pid] if pid else np.zeros_like(mask)
        covering = [candidate_id for candidate_id, area in areas.items() if (area & target).any()]
        geometry = _analysis.mask_stats(mask, target, text)
        remaining, covered = geometry["missed_target_pixels"], geometry["covered_target_pixels"]
        if pid:
            if predictions[pid]["location_status"] != "valid":
                causes.append(_cause("incomplete_candidate_location", candidate_id=pid))
            if (target & ~chosen_area).any():
                causes.append(_cause("linked_area_insufficient", candidate_id=pid))
            if (chosen_area & text & ~target).any():
                causes.append(_cause("linked_area_includes_other_text", candidate_id=pid))
        occ_rows.append(dict(
            id=oid, type=occ["type"], tags=occ.get("tags", []), gold_segments=occ["segments"],
            text_match=match, candidate_id=pid, text_evidence=evidence,
            ocr_segments=parts[oid], ocr_text_status=_ocr_text_status(parts[oid], ocr, unassigned),
            causes=causes, gold_text_diagnostic=gold_text,
            geometry=geometry, paired_candidate_geometry=_analysis.mask_stats(chosen_area, target, text) if pid else None,
            coverage="full" if not remaining else "partial" if covered else "uncovered",
            covering_candidate_ids=covering,
            incidental_candidate_ids=[candidate_id for candidate_id in covering if candidate_id != pid],
            incidental_only_pixels=int((target & mask & ~chosen_area).sum()),
            covered_without_exact_detection_pixels=covered if match != "exact" else 0,
        ))
    prediction_rows = []
    for pid, prediction in predictions.items():
        oid = selected_by_prediction.get(pid)
        match = pairs.get((oid, pid), {"match": "unmatched"})["match"]
        candidate = predictions[pid]
        causes = []
        if match != "exact":
            if not candidate["regions"]:
                causes.append(_cause("unverified_candidate_without_location"))
            elif oid is None:
                if candidate["location_status"] != "valid":
                    causes.append(_cause("unverified_candidate_with_partial_location"))
                elif prediction["type"] != "NAME":
                    causes.append(_cause("contact_rule_extra_candidate"))
                else:
                    signature = _signature(prediction, units)
                    audits = [
                        a["reason"] for a in detection.get("policy_audit", {}).get("N1", ())
                        if a["action"] == "trim" and a.get("result") and _signature(a["result"], units) == signature
                    ]
                    causes.append(_cause("model_extra_candidate", postprocessing_trim_reasons=audits))
            else:
                causes.append(_cause("partial_occurrence_match", occurrence_id=oid))
        prediction_rows.append(dict(
            id=pid, detector_id=prediction["detector_id"], type=prediction["type"], text_match=match, occurrence_id=oid,
            location_status=candidate["location_status"], causes=causes,
            segments=prediction["segments"], region_area_pixels=int(areas[pid].sum()),
        ))
    pixels = _analysis.mask_stats(mask, target_union, text)
    pixels.update(
        full_occurrences=sum(row["coverage"] == "full" for row in occ_rows),
        partial_occurrences=sum(row["coverage"] == "partial" for row in occ_rows),
        uncovered_occurrences=sum(row["coverage"] == "uncovered" for row in occ_rows),
        covered_without_exact_detection_occurrences=sum(
            row["covered_without_exact_detection_pixels"] > 0 for row in occ_rows
        ),
        fully_covered_without_exact_detection_occurrences=sum(
            row["coverage"] == "full" and row["text_match"] != "exact" for row in occ_rows
        ),
        foreground_union_disagreement_pixels=int((target_union ^ gold_union).sum()),
    )
    return dict(
        image_id=image_id, ocr_run_id=run_id,
        statuses=dict(ocr=ocr["status"], detection=detection["status"],
                      detection_configs=detection["config_statuses"],
                      location=linked["stage_statuses"]["location"],
                      overall=linked["status"], state=linked["state"]),
        type_counts=_counts(occurrences, list(predictions.values()), selected, pairs),
        occurrences=occ_rows, predictions=prediction_rows, pixels=pixels,
        name_pairs=_name_pairs(occurrences, targets, selected, pairs, areas, predictions),
        shared_regions=linked["shared_regions"], gold_diagnostic=diagnostic,
        components=_analysis.clean_components(groups), unassigned=unassigned,
    )
