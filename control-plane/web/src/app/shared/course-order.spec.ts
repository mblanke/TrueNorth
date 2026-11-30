// Author: Marc-Andre Blanke
// Created: 2026-11-30T00:00:00Z
import { byCourseNumber, courseNumber } from './course-order';

describe('byCourseNumber', () => {
  it('reads the course number from the name', () => {
    expect(courseNumber('C301 — Advanced Threat Hunting')).toBe(301);
    expect(courseNumber('RMC C208 — Incident Response — End-to-End')).toBe(208);
    expect(courseNumber('Ubuntu basics')).toBeNull();
  });

  it('orders courses by increasing number, not by text', () => {
    const names = [
      'C532 — Live Triage', 'C110 — Intro to Risk Management', 'RMC C208 — Incident Response',
      'Ubuntu basics', 'C208 — Digital Forensics', 'C1010 — Later', 'C101 — Computer Architecture', 'Another',
    ];
    expect(byCourseNumber(names.map(name => ({ name }))).map(c => c.name)).toEqual([
      'C101 — Computer Architecture', 'C110 — Intro to Risk Management', 'C208 — Digital Forensics',
      'RMC C208 — Incident Response', 'C532 — Live Triage', 'C1010 — Later', 'Another', 'Ubuntu basics',
    ]);
  });

  it('leaves its input alone', () => {
    const input = [{ name: 'C2' }, { name: 'C1' }];
    byCourseNumber(input);
    expect(input[0].name).toBe('C2');
  });
});
