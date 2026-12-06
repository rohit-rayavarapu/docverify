import re
from pathlib import Path


KNOWLEDGE_DIR = Path(__file__).resolve().parent / "knowledge-base"


def read_chunks(root: Path = KNOWLEDGE_DIR):
    for path in sorted(root.rglob("*.md")):
        source_path = path.relative_to(root).as_posix()
        lines = path.read_text(encoding="utf-8-sig").splitlines()

        if not lines or lines[0].strip() != "---":
            raise ValueError(f"{source_path}: missing metadata header")

        try:
            end = lines.index("---", 1)
        except ValueError:
            raise ValueError(f"{source_path}: missing closing metadata delimiter") from None

        metadata = {}
        for line in lines[1:end]:
            key, separator, value = line.partition(":")
            if not separator or not value.strip():
                raise ValueError(f"{source_path}: invalid metadata line {line!r}")
            metadata[key.strip()] = value.strip()

        for key in ("source_id", "version", "source_type", "title"):
            if key not in metadata:
                raise ValueError(f"{source_path}: missing {key}")

        version = int(metadata["version"])
        body = "\n".join(lines[end + 1:]).strip()
        if version < 1 or not body:
            raise ValueError(f"{source_path}: expected a positive version and source text")

        paragraphs = re.split(r"\n[ \t]*\n+", body)
        for number, paragraph in enumerate(paragraphs, start=1):
            yield {
                "source_id": metadata["source_id"],
                "source_version": version,
                "source_type": metadata["source_type"],
                "title": metadata["title"],
                "source_path": source_path,
                "chunk_number": number,
                "chunk_text": paragraph.strip(),
            }


if __name__ == "__main__":
    for chunk in read_chunks():
        print(f"{chunk['source_id']} v{chunk['source_version']} "
              f"chunk {chunk['chunk_number']} | {chunk['source_path']}")