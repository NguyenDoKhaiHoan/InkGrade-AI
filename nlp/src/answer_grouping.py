def _bbox(line):
    bbox = line.get("bbox") or line.get("bounding_box") or {}
    if isinstance(bbox, dict):
        return (
            float(bbox.get("x", 0)),
            float(bbox.get("y", 0)),
            float(bbox.get("width", 0)),
            float(bbox.get("height", 0)),
        )
    if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
        x0, y0, x1, y1 = map(float, bbox)
        return x0, y0, max(0.0, x1-x0), max(0.0, y1-y0)
    return 0.0, 0.0, 0.0, 0.0


def assemble_answers(recognition, *, join_lines="\n"):
    """Join recognized answers by question_id and then by OCR page/reading position."""
    regions = {region["region_id"]: region for region in recognition.get("regions", [])
               if isinstance(region, dict) and region.get("region_id")}
    answer_positions = {}
    for region in recognition.get("regions", []):
        if not isinstance(region, dict):
            continue
        text = region.get("recognized_text")
        if isinstance(text, dict):
            text = text.get("text")
        if isinstance(text, str) and text.strip():
            answer_positions[region["region_id"]] = (region.get("page_number", 0),
                                                      *_bbox(region))

    grouped = {}
    for match in recognition.get("question_matches", []):
        if not isinstance(match, dict) or not match.get("question_id"):
            continue
        question_id = str(match["question_id"])
        grouped.setdefault(question_id, {"question_id": question_id, "lines": [], "matches": []})
        grouped[question_id]["matches"].append(match)
    for answer in recognition.get("extracted_answers", []):
        if not isinstance(answer, dict):
            continue
        region_ids = answer.get("region_ids") or []
        positions = [answer_positions[region_id] for region_id in region_ids
                     if region_id in answer_positions]
        joined_matches = [
            match for match in recognition.get("question_matches", [])
            if match.get("answer_id") == answer.get("answer_id")
        ]
        for match in joined_matches:
            question_id = str(match["question_id"])
            item = grouped.setdefault(question_id, {"question_id": question_id, "lines": [], "matches": []})
            text_parts = []
            for region_id in region_ids:
                region = regions.get(region_id)
                if not region:
                    continue
                recognized = region.get("recognized_text")
                if isinstance(recognized, dict):
                    recognized = recognized.get("text")
                if isinstance(recognized, str) and recognized.strip():
                    text_parts.append((region_id, recognized.strip()))
            text_parts.sort(key=lambda part: (
                regions[part[0]].get("page_number", 0),
                _bbox(regions[part[0]])[1],
                _bbox(regions[part[0]])[0],
            ))
            item["lines"].extend(text_parts)
            item["matches"].append(match)
            if answer.get("text"):
                item.setdefault("answer_text", str(answer["text"]).strip())

    result = []
    for question_id, item in grouped.items():
        line_text = join_lines.join(text for _, text in sorted(
            item["lines"], key=lambda part: (
                regions[part[0]].get("page_number", 0),
                _bbox(regions[part[0]])[1],
                _bbox(regions[part[0]])[0],
            )
        ))
        result.append({
            "question_id": question_id,
            "answer": line_text or item.get("answer_text") or "",
            "positions": sorted(answer_positions.values()) if answer_positions else [],
            "question_matches": item["matches"],
        })
    return sorted(result, key=lambda item: (
        min((position[0], position[2], position[1]) for position in item["positions"])
        if item["positions"] else (999999, 999999, 999999)
    ))

