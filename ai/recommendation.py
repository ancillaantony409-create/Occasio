"""
Content-based service recommendation (TF-IDF + cosine similarity).

This is a prototype. It ranks packages by how closely their text matches the
customer's event, then adds small bonuses for location and budget.
It does not guarantee quality and never books anything; the customer chooses.
"""
import re
from sklearn.feature_extraction.text import TfidfVectorizer, ENGLISH_STOP_WORDS
from sklearn.metrics.pairwise import cosine_similarity

TEXT_WEIGHT = 70      # share of the score from text similarity
LOCATION_WEIGHT = 15  # bonus when the location matches
BUDGET_WEIGHT = 15    # bonus when the price fits the budget


def _words(text):
    return {w for w in re.findall(r"[a-z]+", (text or "").lower())
            if w not in ENGLISH_STOP_WORDS and len(w) > 2}


def _package_text(p):
    parts = [p["service_category"], p["package_name"], p["description"], p["business_name"],
             p["business_services"], p["business_description"], p["location"]]
    return " ".join(str(part or "") for part in parts)


def _event_text(e):
    return " ".join(str(part or "") for part in [e["event_type"], e["location"], e["requirements"]])


def recommend_packages(event, packages, top_n=6):
    if not packages:
        return []

    query = _event_text(event)
    query_words = _words(query)
    if not query_words:
        return []  # nothing to compare against

    docs = [_package_text(p) for p in packages]
    vectorizer = TfidfVectorizer(stop_words="english")
    matrix = vectorizer.fit_transform(docs + [query])
    similarity = cosine_similarity(matrix[-1], matrix[:-1]).flatten()
    best = similarity.max() or 1.0  # scale so the closest match scores highest

    results = []
    for p, sim in zip(packages, similarity):
        reasons = []
        score = (sim / best) * TEXT_WEIGHT

        shared = sorted(query_words & _words(_package_text(p)))
        if shared:
            reasons.append("Matches your event: " + ", ".join(shared[:5]))

        event_location = (event.get("location") or "").strip().lower()
        provider_location = (p.get("location") or "").strip().lower()
        if event_location and provider_location and (event_location in provider_location or provider_location in event_location):
            score += LOCATION_WEIGHT
            reasons.append("Based in your event location")

        budget = float(event.get("budget") or 0)
        price = float(p["price"])
        if budget > 0:
            if price <= budget:
                score += BUDGET_WEIGHT
                reasons.append("Within your budget")
            else:
                reasons.append(f"Above your budget by ₹{price - budget:,.0f}")

        results.append({
            "package_id": p["package_id"],
            "organization_id": p["organization_id"],
            "package_name": p["package_name"],
            "service_category": p["service_category"],
            "price": price,
            "business_name": p["business_name"],
            "location": p["location"],
            "business_services": p["business_services"],
            "match_score": min(100, round(score)),
            "reasons": reasons,
        })

    results.sort(key=lambda r: (-r["match_score"], r["price"]))
    return results[:top_n]
