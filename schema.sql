-- Tafsir Fi Zilal Database Schema (SQLite)

CREATE TABLE IF NOT EXISTS tafsir_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tafsir_id TEXT NOT NULL,
    surah INTEGER NOT NULL CHECK (surah BETWEEN 1 AND 114),
    ayah_start INTEGER NOT NULL CHECK (ayah_start >= 1),
    ayah_end INTEGER NOT NULL CHECK (ayah_end >= 1),
    tafsir_text TEXT NOT NULL,
    footnotes TEXT DEFAULT '[]',
    created_at TEXT DEFAULT (datetime('now'))
);

-- Lightning-fast lookup by tafsir + surah + ayah range
CREATE INDEX IF NOT EXISTS idx_lookup
    ON tafsir_entries(tafsir_id, surah, ayah_start, ayah_end);