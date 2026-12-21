/**
 * More requests than any test needs. A loop in the code under test (a retry
 * that never stops, say) passes this limit within milliseconds.
 */
export const MAX_REQUESTS_PER_TEST = 100;
