// Author: Marc-Andre Blanke
// Created: 2026-11-30T00:00:00Z

/** The course number in a name such as "C301 — Advanced Threat Hunting" or
 *  "RMC C208 — Incident Response": 301, 208. Null when the name carries none. */
export function courseNumber(name: string): number | null {
  const m = /\bC(\d+)\b/i.exec(name);
  return m ? Number(m[1]) : null;
}

/** Courses in increasing course number (C101 before C110 before C560). On a tie, the
 *  course without a prefix (Algonquin) comes before the prefixed one (RMC). Names with no
 *  number follow, alphabetically. Returns a new array. */
export function byCourseNumber<T extends { name: string }>(courses: readonly T[]): T[] {
  return [...courses].sort((a, b) => {
    const na = courseNumber(a.name);
    const nb = courseNumber(b.name);
    if (na !== null && nb !== null && na !== nb) return na - nb;
    if (na === null && nb !== null) return 1;
    if (na !== null && nb === null) return -1;
    return a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' });
  });
}
