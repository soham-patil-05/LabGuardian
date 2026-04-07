// src/services/networkService.js — domain_activity DB operations
import { query } from '../db/index.js';

/**
 * Upsert domain activity: increment request_count for each domain entry.
 */
export async function upsertDomainActivity(sessionId, studentId, domainEntries) {
    for (const entry of domainEntries) {
        await query(
            `INSERT INTO domain_activity
               (id, session_id, student_id, domain, request_count, risk_level, last_accessed)
             VALUES (uuid_generate_v4(), $1, $2, $3, $4, $5, now())
             ON CONFLICT (session_id, student_id, domain)
             DO UPDATE SET request_count = domain_activity.request_count + EXCLUDED.request_count,
                           risk_level    = COALESCE(EXCLUDED.risk_level, domain_activity.risk_level),
                           last_accessed = now()`,
            [
                sessionId,
                studentId,
                entry.domain,
                entry.count ?? 1,
                entry.risk_level ?? 'normal',
            ]
        );
    }
}

/**
 * Get aggregated domain activity for a student/session, ordered by request_count desc.
 */
export async function getDomainActivity(sessionId, studentId) {
    const { rows } = await query(
        `SELECT domain, request_count, risk_level, last_accessed
         FROM domain_activity
         WHERE session_id = $1 AND student_id = $2
         ORDER BY request_count DESC
         LIMIT 50`,
        [sessionId, studentId]
    );
    return rows;
}
