"""
AI Vision Extractor using Google Gemini Vision.
Extracts expiry dates, bills, amounts, and medicine details from camera photos.

If extraction fails (no API key, network error, unreadable date) the
extractor returns ``None`` so the bot can ask the user to add the item
manually — it never invents a due date.
"""

import json
import re
from datetime import date
from pathlib import Path
from typing import Any, Dict, Optional

from loguru import logger

import config

ALLOWED_CATEGORIES = {"bill", "medication", "food", "document", "general"}


def _clean_json(raw_text: str) -> dict:
    raw_text = re.sub(r"```(?:json)?", "", raw_text or "").strip()
    match = re.search(r"\{.*\}", raw_text, re.DOTALL)
    if not match:
        raise ValueError("no JSON object in model response")
    return json.loads(match.group(0))


def normalize_extraction(data: dict) -> Optional[Dict[str, Any]]:
    """Validate and normalise the model's JSON. Returns None if the date is unusable."""
    exp = str(data.get("expiry_date", "") or "").strip()
    try:
        exp_date = date.fromisoformat(exp)
    except ValueError:
        return None
    category = str(data.get("category") or "General").strip().lower()
    if category not in ALLOWED_CATEGORIES:
        category = "general"
    try:
        amount = max(0.0, float(data.get("amount") or 0.0))
    except (TypeError, ValueError):
        amount = 0.0
    return {
        "title": (str(data.get("title") or "Unknown Item").strip() or "Unknown Item")[:200],
        "category": category.title(),
        "expiry_date": exp_date.isoformat(),
        "amount": amount,
        "notes": str(data.get("notes") or "").strip()[:500],
    }


class VisionExtractor:
    """Extracts structured item info from images using Gemini Vision."""

    @staticmethod
    def extract_from_image(image_path: Path) -> Optional[Dict[str, Any]]:
        """Send image to Gemini Vision. Returns normalised data, or None if it could not be read."""
        if not config.GEMINI_API_KEY:
            logger.warning("No GEMINI_API_KEY configured — photo extraction unavailable.")
            return None

        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=config.GEMINI_API_KEY)
            img_bytes = Path(image_path).read_bytes()
            image_part = types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg")

            prompt = (
                "Analyze this photo of a bill, receipt, medicine package, or grocery product.\n"
                "Extract the following information in strict valid JSON format:\n"
                "{\n"
                '  "title": "Clear concise name of the item, utility company, or medication",\n'
                '  "category": "Bill" or "Medication" or "Food" or "Document",\n'
                '  "expiry_date": "YYYY-MM-DD format (The due date or expiry/best before date), or empty if not visible",\n'
                '  "amount": Float amount if bill or 0.0,\n'
                '  "notes": "Short notes like dosage instructions, account number, or storage"\n'
                "}\n"
                "Rules: If no explicit year is shown, infer the nearest future year based on today's date ("
                + date.today().isoformat()
                + "). If no date is visible, return an empty expiry_date. Return ONLY JSON."
            )

            response = client.models.generate_content(model=config.GEMINI_MODEL, contents=[image_part, prompt])
            return normalize_extraction(_clean_json(response.text or "{}"))

        except Exception as e:
            logger.error(f"Gemini Vision extraction error: {e}")
            return None
