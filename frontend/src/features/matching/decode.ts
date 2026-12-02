import { array, count, invalid, nullable, object, oneOf, positive, text, year } from '../../shared/api';
import { program as decodeProgram } from '../../catalog/decode';
import type { MatchItem, MatchOption, MatchReason, MatchResponse, MatchTest } from './types';

function score(value: unknown, allowZero = true): number {
    const valueAsCount = count(value);
    if (valueAsCount > 100 || (!allowZero && valueAsCount === 0)) invalid();
    return valueAsCount;
}

function reason(value: unknown): MatchReason {
    const item = object(value);
    return {
        code: text(item.code),
        message: text(item.message),
        testPosition: nullable(item.testPosition, positive),
        subject: nullable(item.subject, text),
        score: nullable(item.score, value => score(value)),
        minScore: nullable(item.minScore, value => score(value, false)),
    };
}

function option(value: unknown): MatchOption {
    const item = object(value);
    return {
        subject: text(item.subject),
        title: text(item.title),
        minScore: nullable(item.minScore, value => score(value, false)),
        providedScore: nullable(item.providedScore, value => score(value)),
        state: oneOf(item.state, ['passed', 'failed', 'missing', 'unknown']),
    };
}

function test(value: unknown): MatchTest {
    const item = object(value);
    const options = array(item.options, option);
    if (!options.length) invalid();
    return {
        position: positive(item.position),
        kind: oneOf(item.kind, ['required', 'additional']),
        options,
        state: oneOf(item.state, ['passed', 'failed', 'unknown']),
    };
}

function item(value: unknown): MatchItem {
    const data = object(value);
    const status = oneOf(data.status, ['eligible', 'ineligible', 'unknown']);
    const program = decodeProgram(data.program);
    // An allowance or refusal is impossible without the reviewed rules on the same DTO.
    if (status !== 'unknown' && !program.examRequirements) invalid();
    return {
        program,
        status,
        reasons: array(data.reasons, reason),
        tests: array(data.tests, test),
    };
}

export function matchResponse(value: unknown): MatchResponse {
    const data = object(value);
    if (data.officialResultAvailable !== false) invalid();
    const items = array(data.items, item);
    const responseYear = year(data.year);
    if (items.length !== count(data.total) || items.some(entry => entry.program.year !== responseYear)
        || new Set(items.map(entry => entry.program.id)).size !== items.length) invalid();
    return {
        modelVersion: oneOf(data.modelVersion, ['exam-match-v1']),
        year: responseYear,
        items,
        total: items.length,
        assumptions: array(data.assumptions, text),
        disclaimer: text(data.disclaimer),
        officialResultAvailable: false,
    };
}
