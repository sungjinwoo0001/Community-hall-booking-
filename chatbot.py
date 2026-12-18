import json
import math
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

NEARBY_RADIUS_KM = 25

LOCATION_ALIASES = {
    "bangalore": "Bengaluru",
    "bengaluru": "Bengaluru",
    "blr": "Bengaluru",
    "mysore": "Mysore",
    "mysuru": "Mysore",
    "ponnampet": "Ponnampet",
    "gonikoppal": "Gonikoppal",
    "virajpet": "Virajpet",
    "kushalnagar": "Kushalnagar",
    "metagalli": "Metagalli",
    "gaganachumbi": "Gaganachumbi",
    "jayanagar": "Jayanagar",
    "vijayanagar": "Vijayanagar",
    "dattagalli": "Dattagalli",
    "jc road": "J.C. Road",
    "j.c. road": "J.C. Road",
    "malleswaram": "Malleswaram",
    "basavanagudi": "Basavanagudi",
    "rajarajeshwari": "Rajarajeshwari",
    "rr nagar": "Rajarajeshwari",
    "rt nagar": "RT Nagar",
    "hsr": "HSR Layout",
    "hsr layout": "HSR Layout",
}

EVENT_KEYWORDS = {
    "wedding": ["wedding", "reception", "grand"],
    "marriage": ["wedding", "reception", "grand"],
    "kalyana": ["wedding", "reception"],
    "reception": ["reception", "wedding"],
    "engagement": ["engagement", "reception", "celebration"],
    "birthday": ["birthday", "celebration", "party", "gathering"],
    "bday": ["birthday", "celebration"],
    "party": ["party", "celebration", "birthday"],
    "concert": ["concert", "recital", "cultural", "auditorium", "arts"],
    "music": ["concert", "recital", "cultural", "arts"],
    "classical": ["classical", "recital", "cultural", "arts"],
    "dance": ["cultural", "recital", "auditorium", "arts"],
    "play": ["play", "cultural", "auditorium"],
    "drama": ["play", "cultural", "auditorium"],
    "cultural": ["cultural", "arts", "recital", "auditorium"],
    "conference": ["conference", "convention", "lecture", "seminar"],
    "seminar": ["conference", "lecture", "workshop"],
    "meeting": ["meeting", "lecture", "meetup"],
    "corporate": ["conference", "convention", "meeting"],
    "workshop": ["workshop", "gathering", "meetup"],
    "exhibition": ["exhibition", "convention"],
    "expo": ["exhibition", "convention"],
    "naming": ["naming", "ceremony", "family"],
    "family": ["family", "celebration", "gathering"],
}


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    dlat, dlng = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlng / 2) ** 2
    return r * 2 * math.asin(math.sqrt(a))


def attach_distances(halls: list[dict], origin: tuple[float, float]) -> None:
    """Attach distance_km via Google Maps Distance Matrix API when keyed, else Haversine."""
    ulat, ulng = origin
    targets = [h for h in halls if h.get("lat") is not None and h.get("lng") is not None]
    if not targets:
        return
    api_key = os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()
    if api_key:
        dests = "|".join(f"{h['lat']},{h['lng']}" for h in targets[:25])
        url = f"https://maps.googleapis.com/maps/api/distancematrix/json?origins={ulat},{ulng}&destinations={dests}&key={api_key}"
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            elements = data.get("rows", [{}])[0].get("elements", [])
            if data.get("status") == "OK" and len(elements) == len(targets[:25]):
                for h, el in zip(targets[:25], elements):
                    if el.get("status") == "OK":
                        h["distance_km"] = round(el["distance"]["value"] / 1000, 1)
                return
        except (urllib.error.URLError, KeyError, IndexError, TimeoutError, ValueError):
            pass
    for h in targets:
        h["distance_km"] = round(distance_km(ulat, ulng, h["lat"], h["lng"]), 1)


def fetch_live_nearby_halls(origin: tuple[float, float], radius_km: float = NEARBY_RADIUS_KM, limit: int = 8) -> list[dict]:
    """Fetch real nearby halls via Google Places (if keyed) or keyless OpenStreetMap Photon."""
    ulat, ulng = origin
    results = []
    api_key = os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()
    try:
        if api_key:
            params = urllib.parse.urlencode({
                "location": f"{ulat},{ulng}",
                "radius": int(radius_km * 1000),
                "keyword": "community hall convention hall function hall",
                "key": api_key,
            })
            url = f"https://maps.googleapis.com/maps/api/place/nearbysearch/json?{params}"
            with urllib.request.urlopen(url, timeout=5) as resp:
                places = json.loads(resp.read().decode("utf-8")).get("results", [])
            for p in places:
                loc = p.get("geometry", {}).get("location", {})
                plat, plng = loc.get("lat"), loc.get("lng")
                if not p.get("name") or plat is None or plng is None:
                    continue
                dist = round(distance_km(ulat, ulng, plat, plng), 1)
                if dist <= radius_km:
                    results.append({
                        "id": None, "name": p["name"], "location": p.get("vicinity") or "Nearby",
                        "capacity": None, "price": None, "emoji": "🏛️",
                        "description": "Live venue from Google Maps",
                        "lat": plat, "lng": plng, "distance_km": dist, "available": True,
                        "maps_url": f"https://www.google.com/maps/dir/?api=1&origin={ulat},{ulng}&destination={plat},{plng}",
                    })
        else:
            d = radius_km / 111.0
            bbox = f"{ulng - d:.4f},{ulat - d:.4f},{ulng + d:.4f},{ulat + d:.4f}"
            url = (
                f"https://photon.komoot.io/api/?q=hall&lat={ulat}&lon={ulng}&bbox={bbox}"
                f"&osm_tag=amenity:community_centre&osm_tag=amenity:events_venue"
                f"&osm_tag=amenity:conference_centre&limit={limit * 2}"
            )
            req = urllib.request.Request(url, headers={"User-Agent": "HallSpaceApp/1.0"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                feats = json.loads(resp.read().decode("utf-8")).get("features", [])
            for f in feats:
                props = f.get("properties", {})
                coords = f.get("geometry", {}).get("coordinates", [])
                name = (props.get("name") or "").strip()
                if not name or len(coords) < 2:
                    continue
                plng, plat = coords[0], coords[1]
                dist = round(distance_km(ulat, ulng, plat, plng), 1)
                if dist > radius_km:
                    continue
                area = ", ".join(x for x in (props.get("district") or props.get("locality"), props.get("city") or props.get("state")) if x) or "Nearby"
                kind = (props.get("osm_value") or "community_hall").replace("_", " ")
                results.append({
                    "id": None, "name": name, "location": area,
                    "capacity": None, "price": None, "emoji": "🏛️",
                    "description": f"Live map venue ({kind})",
                    "lat": plat, "lng": plng, "distance_km": dist, "available": True,
                    "maps_url": f"https://www.google.com/maps/dir/?api=1&origin={ulat},{ulng}&destination={plat},{plng}",
                })
    except (urllib.error.URLError, KeyError, IndexError, TimeoutError, ValueError):
        return []
    seen = set()
    unique = []
    for r in results:
        key = r["name"].lower()
        if key not in seen:
            seen.add(key)
            unique.append(r)
    return unique[:limit]


def _to_24h(hour_str: str, minute_str: str | None, meridiem: str | None) -> str | None:
    hour = int(hour_str)
    minute = int(minute_str or 0)
    if meridiem:
        meridiem = meridiem.lower()
        if meridiem == "pm" and hour != 12:
            hour += 12
        elif meridiem == "am" and hour == 12:
            hour = 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return f"{hour:02d}:{minute:02d}"


def parse_query(text: str) -> dict:
    """Extract location, capacity, budget, event type, and schedule hints from natural text."""
    low = text.lower().strip()
    criteria = {
        "location": None,
        "guests": None,
        "max_price": None,
        "sort_by": None,
        "event_terms": [],
        "event_label": None,
        "date": None,
        "start_time": None,
        "end_time": None,
        "reset": any(p in low for p in ("all halls", "show all", "start over", "reset", "any city", "anywhere")),
        "near_me": bool(re.search(r"\b(near\s*me|nearby|closest|nearest|around\s*me|my\s*location)\b", low)),
        "greeting": bool(re.fullmatch(r"(hi|hello|hey|hii+|good\s+(morning|afternoon|evening)|namaste)[!.\s]*", low)),
    }

    for alias in sorted(LOCATION_ALIASES, key=len, reverse=True):
        if re.search(rf"\b{re.escape(alias)}\b", low):
            criteria["location"] = LOCATION_ALIASES[alias]
            break

    guest_match = re.search(
        r"(\d{1,5})\s*\+?\s*(?:guests?|people|persons|pax|attendees|members|seats|capacity)\b",
        low,
    )
    if not guest_match:
        guest_match = re.search(
            r"\bfor\s+(\d{1,5})(?!\s*(?:hr|hrs|hour|hours|rs|inr|rupees|pm|am|:|-|/))\b",
            low,
        )
    if guest_match:
        val = int(guest_match.group(1))
        if 1 <= val <= 50000:
            criteria["guests"] = val

    price_match = re.search(
        r"(?:under|below|less than|within|max|up to|upto|budget(?:\s+of)?)\s*(?:rs\.?|inr|₹)?\s*(\d{2,6})\b",
        low,
    )
    if not price_match:
        price_match = re.search(r"(?:₹|rs\.?|inr)\s*(\d{2,6})\b", low)
    if price_match:
        criteria["max_price"] = int(price_match.group(1))

    if any(w in low for w in ("cheap", "cheapest", "budget", "affordable", "economical", "low cost", "lowest")):
        criteria["sort_by"] = "price_asc"
    elif any(w in low for w in ("largest", "biggest", "huge", "grand", "spacious", "max capacity")):
        criteria["sort_by"] = "capacity_desc"

    matched_terms = []
    for kw, synonyms in EVENT_KEYWORDS.items():
        if re.search(rf"\b{re.escape(kw)}s?\b", low):
            if not criteria["event_label"]:
                criteria["event_label"] = kw
            for term in synonyms:
                if term not in matched_terms:
                    matched_terms.append(term)
    criteria["event_terms"] = matched_terms

    date_match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", low)
    time_source = low
    if date_match:
        criteria["date"] = date_match.group(1)
        time_source = low[:date_match.start()] + " " + low[date_match.end():]
    elif "tomorrow" in low:
        criteria["date"] = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    elif "today" in low:
        criteria["date"] = datetime.now().strftime("%Y-%m-%d")

    range_match = re.search(
        r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*(?:to|-|–)\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b",
        time_source,
    )
    if range_match and any(range_match.group(i) for i in (2, 3, 5, 6)) or (range_match and " to " in range_match.group(0)):
        s_time = _to_24h(range_match.group(1), range_match.group(2), range_match.group(3) or range_match.group(6))
        e_time = _to_24h(range_match.group(4), range_match.group(5), range_match.group(6) or range_match.group(3))
        if s_time and e_time and e_time > s_time:
            criteria["start_time"] = s_time
            criteria["end_time"] = e_time
            criteria["date"] = criteria["date"] or datetime.now().strftime("%Y-%m-%d")
    else:
        single_time = re.search(r"\b(?:at|from)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b", time_source)
        if single_time and (single_time.group(2) or single_time.group(3)):
            s_time = _to_24h(single_time.group(1), single_time.group(2), single_time.group(3))
            if s_time:
                hrs_match = re.search(r"(\d{1,2})\s*(?:hours?|hrs?)\b", time_source)
                duration = int(hrs_match.group(1)) if hrs_match else 2
                s_dt = datetime.strptime(s_time, "%H:%M")
                e_dt = s_dt + timedelta(hours=max(1, min(duration, 12)))
                criteria["start_time"] = s_time
                criteria["end_time"] = "23:59" if e_dt.date() > s_dt.date() else e_dt.strftime("%H:%M")
                criteria["date"] = criteria["date"] or datetime.now().strftime("%Y-%m-%d")

    return criteria


def merge_with_history(current: dict, history: list[dict]) -> dict:
    """Carry over prior search constraints for conversational follow-ups unless reset."""
    if current.get("reset") or current.get("greeting"):
        return current

    merged = dict(current)
    for item in reversed(history[-6:]):
        if item.get("role") != "user":
            continue
        prev = parse_query(item.get("content", ""))
        if prev.get("reset"):
            break
        keys = ("guests", "max_price", "sort_by", "date", "start_time", "end_time", "event_label")
        if not current.get("near_me"):
            keys = ("location",) + keys
        for key in keys:
            if merged.get(key) is None and prev.get(key) is not None:
                merged[key] = prev[key]
        if not merged["event_terms"] and prev["event_terms"]:
            merged["event_terms"] = prev["event_terms"]
    return merged


def _score_hall(hall: dict, criteria: dict) -> tuple:
    text = f"{hall['name']} {hall['description']}".lower()
    event_hits = sum(1 for term in criteria["event_terms"] if term in text)
    avail_bonus = 1 if hall.get("available", True) else -10

    guests = criteria.get("guests")
    fit_bonus = 0
    if guests and hall["capacity"] >= guests:
        fit_bonus = 2 if hall["capacity"] <= guests * 2.2 else 1

    if criteria.get("sort_by") == "capacity_desc":
        return (-avail_bonus, -event_hits, -hall["capacity"], hall["price"])
    if criteria.get("sort_by") == "price_asc":
        return (-avail_bonus, hall["price"], -event_hits, -fit_bonus)
    return (-avail_bonus, -event_hits, -fit_bonus, hall["price"])


def _build_hall_url(hall_id: int, criteria: dict) -> str:
    params = []
    if criteria.get("date"):
        params.append(f"date={criteria['date']}")
    if criteria.get("start_time"):
        params.append(f"start_time={criteria['start_time']}")
    if criteria.get("end_time"):
        params.append(f"end_time={criteria['end_time']}")
    return f"/hall/{hall_id}" + (f"?{'&'.join(params)}" if params else "")


def _format_reason(hall: dict, criteria: dict) -> str:
    if not hall.get("id"):
        return f"{hall['distance_km']} km away · {hall['description']}"
    parts = [f"Up to {hall['capacity']} guests", f"₹{hall['price']:.0f}/hr"]
    if hall.get("distance_km") is not None:
        parts.insert(0, f"{hall['distance_km']} km away")
    if criteria.get("date"):
        if criteria.get("start_time") and not hall.get("available", True):
            parts.append("Booked for that slot")
        elif criteria.get("start_time"):
            parts.append(f"Available {criteria['start_time']}–{criteria['end_time']}")
        elif hall.get("slots"):
            parts.append(f"Booked: {', '.join(hall['slots'])}")
        else:
            parts.append(f"Free all day on {criteria['date']}")
    return " · ".join(parts)


def _try_gemini_reply(user_message: str, history: list[dict], recs: list[dict], fallback_reply: str) -> tuple[str, str]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key or not recs:
        return fallback_reply, "HallSpace AI"

    catalog_lines = [
        f"- {r['name']} ({r['location']}): capacity {r['capacity']}, ₹{r['price']:.0f}/hr, {r['description']} [{r['reason']}]"
        for r in recs
    ]
    recent = "\n".join(f"{m.get('role', 'user')}: {m.get('content', '')}" for m in history[-4:])
    prompt = (
        "You are HallSpace AI, a concise, helpful community hall booking assistant for Mysuru, Bengaluru, and Kodagu.\n"
        "Recommend ONLY from the matching venues listed below. Be brief (2-4 sentences), friendly, and mention why the top venues fit.\n\n"
        f"Recent conversation:\n{recent}\n\n"
        f"User request: {user_message}\n\n"
        "Matching venues:\n" + "\n".join(catalog_lines)
    )
    payload = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        if text:
            return text, "HallSpace AI · Gemini"
    except (urllib.error.URLError, KeyError, IndexError, TimeoutError, ValueError):
        pass
    return fallback_reply, "HallSpace AI"


def generate_chat_response(
    con, message: str, history: list[dict] | None = None, user_coords: tuple[float, float] | None = None
) -> dict:
    """Return a conversational recommendation reply and structured hall cards."""
    history = history or []
    raw_criteria = parse_query(message)
    criteria = merge_with_history(raw_criteria, history)

    halls = [dict(r) for r in con.execute("SELECT * FROM halls ORDER BY price").fetchall()]
    if user_coords:
        attach_distances(halls, user_coords)

    if criteria.get("near_me") and not user_coords:
        return {
            "reply": "Please allow location access in your browser (or click 📍 Near me on the page) so I can find halls closest to your device.",
            "recommendations": [],
            "powered_by": "HallSpace AI",
        }

    if criteria.get("date"):
        bookings = con.execute(
            "SELECT hall_id, start_time, end_time FROM bookings WHERE booking_date=? AND status!='Cancelled' ORDER BY start_time",
            (criteria["date"],),
        ).fetchall()
        for hall in halls:
            slots = [b for b in bookings if b["hall_id"] == hall["id"]]
            hall["slots"] = [f"{b['start_time']}–{b['end_time']}" for b in slots]
            if criteria.get("start_time") and criteria.get("end_time"):
                hall["available"] = not any(
                    b["start_time"] < criteria["end_time"] and b["end_time"] > criteria["start_time"]
                    for b in slots
                )
            else:
                hall["available"] = True
    else:
        for hall in halls:
            hall["slots"] = []
            hall["available"] = True

    if raw_criteria["greeting"]:
        nearby = [h for h in halls if h.get("distance_km", 99999) <= NEARBY_RADIUS_KM] if user_coords else []
        if user_coords and len(nearby) < 4:
            seen = {h["name"].lower() for h in nearby}
            nearby.extend(h for h in fetch_live_nearby_halls(user_coords, limit=4) if h["name"].lower() not in seen)
        if nearby:
            picks = nearby[:4]
            greet_reply = f"Hi! Here are halls within {NEARBY_RADIUS_KM} km of your device, or tell me your guest count, budget, or event type."
        else:
            sample = sorted(halls, key=lambda h: (h["location"], h["price"]))
            picks = [h for h in sample if "Mysore" in h["location"]][:2] + [h for h in sample if "Bengaluru" in h["location"]][:2]
            if not picks:
                picks = sample[:3]
            greet_reply = "Hi! Tell me your city (Mysore, Bengaluru, or Kodagu), expected guest count, event type, or hourly budget, and I'll recommend the best halls for you."
        return {
            "reply": greet_reply,
            "recommendations": [
                {
                    "id": h["id"],
                    "name": h["name"],
                    "location": h["location"],
                    "capacity": h["capacity"],
                    "price": int(h["price"]) if h["price"] is not None else None,
                    "emoji": h["emoji"],
                    "description": h["description"],
                    "available": h["available"],
                    "reason": _format_reason(h, criteria),
                    "url": _build_hall_url(h["id"], criteria) if h["id"] else h["maps_url"],
                }
                for h in picks
            ],
            "powered_by": "HallSpace AI",
        }

    if criteria.get("near_me") and user_coords:
        halls = [h for h in halls if h.get("distance_km", 99999) <= NEARBY_RADIUS_KM]
        if not criteria.get("guests") and not criteria.get("max_price") and not criteria.get("date"):
            seen = {h["name"].lower() for h in halls}
            halls.extend(h for h in fetch_live_nearby_halls(user_coords, limit=6) if h["name"].lower() not in seen)
        if not halls:
            return {
                "reply": f"No halls were found within {NEARBY_RADIUS_KM} km of your device location.",
                "recommendations": [],
                "powered_by": "HallSpace AI",
            }

    def apply_filters(loc, guests, max_price):
        res = halls
        if loc:
            res = [h for h in res if loc.lower() in h["location"].lower()]
        if guests:
            res = [h for h in res if h["capacity"] >= guests]
        if max_price:
            res = [h for h in res if h["price"] <= max_price]
        return res

    matches = apply_filters(criteria["location"], criteria["guests"], criteria["max_price"])
    relaxed_note = ""

    if not matches and criteria["location"]:
        # Try relaxing price first, then capacity within the requested city
        if criteria["max_price"]:
            matches = apply_filters(criteria["location"], criteria["guests"], None)
            if matches:
                relaxed_note = f"No halls in {criteria['location']} matched under ₹{criteria['max_price']}/hr, so here are the closest options in {criteria['location']}."
        if not matches and criteria["guests"]:
            matches = apply_filters(criteria["location"], None, criteria["max_price"])
            if matches:
                relaxed_note = f"No single hall in {criteria['location']} fits {criteria['guests']} guests; here are the largest options there."
        if not matches:
            matches = apply_filters(criteria["location"], None, None)
            if matches:
                relaxed_note = f"Here are the available halls in {criteria['location']} closest to your request."

    if not matches:
        matches = apply_filters(None, criteria["guests"], criteria["max_price"])
        if matches and criteria["location"]:
            relaxed_note = f"I couldn't find an exact match in {criteria['location']}, so here are matching halls across other cities."

    if not matches:
        matches = sorted(halls, key=lambda h: -h["capacity"])[:4]
        relaxed_note = "No exact match fit all filters, so here are our top spacious venues."

    ranked = sorted(matches, key=lambda h: (0 if h["id"] else 1, _score_hall(h, criteria) if h["id"] else (0,)))[:4]

    summary_bits = []
    if criteria.get("near_me") and user_coords:
        summary_bits.append(f"within {NEARBY_RADIUS_KM} km of your location")
    if criteria.get("location"):
        summary_bits.append(f"in {criteria['location']}")
    if criteria.get("guests"):
        summary_bits.append(f"for {criteria['guests']}+ guests")
    if criteria.get("max_price"):
        summary_bits.append(f"under ₹{criteria['max_price']}/hr")
    if criteria.get("date"):
        slot_txt = f" ({criteria['start_time']}–{criteria['end_time']})" if criteria.get("start_time") else ""
        summary_bits.append(f"on {criteria['date']}{slot_txt}")

    event_prefix = f"{criteria['event_label']} " if criteria.get("event_label") else ""
    if relaxed_note:
        fallback_reply = relaxed_note
    elif summary_bits or event_prefix:
        fallback_reply = f"Here are the best {event_prefix}halls {' '.join(summary_bits)}:".replace(" :", ":")
    else:
        fallback_reply = "Here are top community hall recommendations based on capacity, value, and popularity:"

    recs = [
        {
            "id": h["id"],
            "name": h["name"],
            "location": h["location"],
            "capacity": h["capacity"],
            "price": int(h["price"]) if h["price"] is not None else None,
            "emoji": h["emoji"],
            "description": h["description"],
            "available": h["available"],
            "reason": _format_reason(h, criteria),
            "url": _build_hall_url(h["id"], criteria) if h["id"] else h["maps_url"],
        }
        for h in ranked
    ]

    reply, powered_by = _try_gemini_reply(message, history, recs, fallback_reply)
    return {"reply": reply, "recommendations": recs, "powered_by": powered_by}
