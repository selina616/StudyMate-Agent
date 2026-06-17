from __future__ import annotations

import os
import subprocess
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Any

from pptx import Presentation
from docx import Document
from pypdf import PdfReader

BASE_DIR = Path(__file__).resolve().parent
STUDY_DIR = BASE_DIR / "study_materials"
OUTPUT_DIR = BASE_DIR / "outputs"

SUPPORTED_EXTENSIONS = {".txt", ".md", ".pptx", ".docx", ".pdf"}


def _safe_path(base_dir: Path, user_path: str) -> Path:
    """
    Resolve a user-provided path safely under a fixed base directory.
    This prevents paths such as ../../secret.txt from being read.
    """
    candidate = (base_dir / user_path).resolve()
    base_resolved = base_dir.resolve()

    if not str(candidate).startswith(str(base_resolved)):
        raise ValueError(f"Unsafe path: {user_path}")

    return candidate


def list_study_files(folder: str = "study_materials") -> Dict[str, Any]:
    """
    List supported study material files under the study_materials folder.
    """
    target_dir = STUDY_DIR if folder == "study_materials" else _safe_path(BASE_DIR, folder)

    if not target_dir.exists():
        return {
            "ok": False,
            "error": f"Folder does not exist: {target_dir}",
            "files": [],
        }

    files: List[Dict[str, Any]] = []

    for path in sorted(target_dir.rglob("*")):
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
            relative_path = path.relative_to(BASE_DIR).as_posix()
            files.append(
                {
                    "name": path.name,
                    "path": relative_path,
                    "extension": path.suffix.lower(),
                    "size_kb": round(path.stat().st_size / 1024, 2),
                }
            )

    return {
        "ok": True,
        "count": len(files),
        "files": files,
    }


def _read_txt_or_md(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def _read_pptx(path: Path) -> str:
    presentation = Presentation(str(path))
    slide_texts: List[str] = []

    for index, slide in enumerate(presentation.slides, start=1):
        parts: List[str] = []

        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text:
                text = shape.text.strip()
                if text:
                    parts.append(text)

        if parts:
            slide_texts.append(f"[Slide {index}]\n" + "\n".join(parts))

    return "\n\n".join(slide_texts)


def _read_docx(path: Path) -> str:
    document = Document(str(path))
    paragraphs = [p.text.strip() for p in document.paragraphs if p.text.strip()]
    return "\n".join(paragraphs)

def _read_pdf(path: Path) -> str:
    reader = PdfReader(str(path))
    page_texts: List[str] = []

    for index, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        text = text.strip()
        if text:
            page_texts.append(f"[Page {index}]\n{text}")

    return "\n\n".join(page_texts)

def read_study_file(file_path: str, max_chars: int = 12000) -> Dict[str, Any]:
    """
    Read one study file from the project folder.
    Supports txt, md, pptx, and docx.
    The returned text is truncated to avoid overwhelming the LLM context.
    """
    path = _safe_path(BASE_DIR, file_path)

    if not path.exists():
        return {
            "ok": False,
            "error": f"File does not exist: {file_path}",
            "content": "",
        }

    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        return {
            "ok": False,
            "error": f"Unsupported file type: {path.suffix}",
            "content": "",
        }

    try:
        if path.suffix.lower() in {".txt", ".md"}:
            content = _read_txt_or_md(path)
        elif path.suffix.lower() == ".pptx":
            content = _read_pptx(path)
        elif path.suffix.lower() == ".docx":
            content = _read_docx(path)
        elif path.suffix.lower() == ".pdf":
            content = _read_pdf(path)
        else:
            content = ""
    except Exception as exc:
        return {
            "ok": False,
            "error": f"Failed to read file: {exc}",
            "content": "",
        }

    original_length = len(content)
    truncated = original_length > max_chars
    content = content[:max_chars]

    return {
        "ok": True,
        "file_path": file_path,
        "characters_returned": len(content),
        "original_characters": original_length,
        "truncated": truncated,
        "content": content,
    }


def search_study_materials(query: str, max_results: int = 8, context_chars: int = 500) -> Dict[str, Any]:
    """
    Search all supported study materials for a keyword.
    This is useful when there are many PPTs or homework answer files.
    """
    query_lower = query.lower().strip()

    if not query_lower:
        return {
            "ok": False,
            "error": "Query cannot be empty.",
            "results": [],
        }

    all_files = list_study_files()
    if not all_files.get("ok"):
        return all_files

    results: List[Dict[str, Any]] = []

    for file_info in all_files["files"]:
        file_path = file_info["path"]
        read_result = read_study_file(file_path, max_chars=50000)

        if not read_result.get("ok"):
            continue

        content = read_result.get("content", "")
        content_lower = content.lower()
        start = content_lower.find(query_lower)

        if start == -1:
            continue

        snippet_start = max(0, start - context_chars // 2)
        snippet_end = min(len(content), start + len(query) + context_chars // 2)
        snippet = content[snippet_start:snippet_end].replace("\n\n", "\n").strip()

        results.append(
            {
                "file_path": file_path,
                "matched_query": query,
                "snippet": snippet,
            }
        )

        if len(results) >= max_results:
            break

    return {
        "ok": True,
        "query": query,
        "count": len(results),
        "results": results,
    }


def calculate_days_until_exam(exam_date: str) -> Dict[str, Any]:
    """
    Calculate the number of days from today to an exam date.
    Expected date format: YYYY-MM-DD.
    """
    try:
        target_date = datetime.strptime(exam_date, "%Y-%m-%d").date()
    except ValueError:
        return {
            "ok": False,
            "error": "Invalid date format. Please use YYYY-MM-DD.",
        }

    today = date.today()
    days_left = (target_date - today).days

    return {
        "ok": True,
        "today": today.isoformat(),
        "exam_date": target_date.isoformat(),
        "days_left": days_left,
    }

def analyze_study_materials() -> Dict[str, Any]:
    """
    Analyze the structure of local study materials.

    This tool helps the agent understand:
    - how many slide files and exercise files exist;
    - which OS chapter each file may correspond to;
    - estimated topic difficulty;
    - whether exercises should be integrated into the review plan.
    """
    files_result = list_study_files()

    if not files_result.get("ok"):
        return files_result

    files = files_result.get("files", [])

    topic_rules = {
        "OS-1": ("Operating system overview", "low"),
        "OS-2": ("Operating system structures", "low"),
        "OS-3": ("Processes", "medium"),
        "OS-4": ("Threads and concurrency", "medium"),
        "OS-5": ("CPU scheduling", "high"),
        "OS-6": ("Process synchronization", "high"),
        "OS-7": ("Deadlocks", "medium"),
        "OS-8": ("Memory management", "high"),
        "OS-9": ("Virtual memory", "high"),
        "OS-10": ("File-system interface", "medium"),
        "OS-11": ("File-system implementation", "high"),
        "OS-12": ("Mass-storage structure", "medium"),
        "OS-13": ("I/O systems", "medium"),
    }

    slide_files: List[Dict[str, Any]] = []
    exercise_files: List[Dict[str, Any]] = []
    other_files: List[Dict[str, Any]] = []

    for file_info in files:
        path = file_info["path"]
        name = file_info["name"]
        lower_path = path.lower()
        matched_topic = None
        difficulty = "unknown"

        for chapter_key, (topic, level) in topic_rules.items():
            if chapter_key.lower() in lower_path or chapter_key.lower() in name.lower():
                matched_topic = topic
                difficulty = level
                break

        enriched = {
            **file_info,
            "topic": matched_topic,
            "estimated_difficulty": difficulty,
        }

        if "exercise" in lower_path or "answer" in lower_path or "答案" in lower_path or "作业" in lower_path:
            enriched["material_type"] = "exercise_or_answer"
            enriched["priority"] = "high"
            exercise_files.append(enriched)
        elif "ppt" in lower_path or name.lower().endswith((".pptx", ".pdf")):
            enriched["material_type"] = "slide"
            enriched["priority"] = "normal"
            slide_files.append(enriched)
        else:
            enriched["material_type"] = "other"
            enriched["priority"] = "normal"
            other_files.append(enriched)

    difficulty_summary = {
        "high": sum(1 for item in slide_files if item["estimated_difficulty"] == "high"),
        "medium": sum(1 for item in slide_files if item["estimated_difficulty"] == "medium"),
        "low": sum(1 for item in slide_files if item["estimated_difficulty"] == "low"),
        "unknown": sum(1 for item in slide_files if item["estimated_difficulty"] == "unknown"),
    }

    return {
        "ok": True,
        "total_files": len(files),
        "slide_count": len(slide_files),
        "exercise_or_answer_count": len(exercise_files),
        "other_count": len(other_files),
        "difficulty_summary": difficulty_summary,
        "slide_files": slide_files,
        "exercise_or_answer_files": exercise_files,
        "other_files": other_files,
        "planning_recommendations": [
            "Do not schedule one slide file per day mechanically.",
            "Allocate more time to high-difficulty topics such as scheduling, synchronization, memory management, virtual memory, and file-system implementation.",
            "Integrate exercise and answer files throughout the plan after related topics.",
            "Reserve the final stage for comprehensive review, weak-point checking, and practice questions.",
        ],
    }

def save_review_material(file_name: str, content: str) -> Dict[str, Any]:
    """
    Save generated review material to the outputs folder.
    Only markdown and text files are allowed.
    """
    OUTPUT_DIR.mkdir(exist_ok=True)

    if not file_name.endswith((".md", ".txt")):
        file_name = f"{file_name}.md"

    path = _safe_path(OUTPUT_DIR, file_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")

    return {
        "ok": True,
        "saved_path": path.relative_to(BASE_DIR).as_posix(),
        "characters_written": len(content),
    }


AVAILABLE_TOOLS = {
    "list_study_files": list_study_files,
    "read_study_file": read_study_file,
    "search_study_materials": search_study_materials,
    "analyze_study_materials": analyze_study_materials,
    "calculate_days_until_exam": calculate_days_until_exam,
    "save_review_material": save_review_material,
}