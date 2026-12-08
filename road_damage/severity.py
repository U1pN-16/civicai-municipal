BASE = {"pothole": 2, "alligator_crack": 1,
        "longitudinal_crack": 0, "transverse_crack": 0}
RANK = {"low": 0, "medium": 1, "high": 2}


def severity(label, conf, area_ratio):
    score = BASE.get(label, 0)
    if area_ratio > 0.05:
        score += 2
    elif area_ratio > 0.01:
        score += 1
    if conf > 0.7:
        score += 1
    return "high" if score >= 4 else "medium" if score >= 2 else "low"


def worst(levels):
    return max(levels, key=lambda s: RANK[s]) if levels else None
