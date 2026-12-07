import { array, bool, count, date, invalid, nullable, object, oneOf, text } from './api';
import { EXAM_SUBJECTS, type ExamSubject } from './examSubjects';

export type ProfileTheme = 'system' | 'light' | 'dark';
export const NOTIFICATION_REFRESH = ['manual', 'minute', 'five_minutes'] as const;
export type NotificationRefresh = typeof NOTIFICATION_REFRESH[number];
export type ProfileExam = { subject: ExamSubject; score: number };
export type AccountProfile = {
    displayName: string | null;
    city: string | null;
    targetYear: number | null;
    exams: ProfileExam[];
    preferences: { theme: ProfileTheme; notifications: boolean; notificationRefresh?: NotificationRefresh };
    consents: { personalData: boolean; notifications: boolean };
    updatedAt: string | null;
};
export type AccountProfileWrite = Omit<AccountProfile, 'updatedAt'>;

const subjects = EXAM_SUBJECTS.map(([subject]) => subject);
const themes = ['system', 'light', 'dark'] as const;

function optionalText(value: unknown, limit: number): string | null {
    if (value === null) return null;
    const result = text(value);
    if (!result || result.length > limit || result.trim() !== result) invalid();
    return result;
}

function year(value: unknown): number | null {
    if (value === null) return null;
    const result = count(value);
    return result >= 2020 && result <= 2100 ? result : invalid();
}

function exam(value: unknown): ProfileExam {
    const v = object(value);
    const score = count(v.score);
    if (score > 100) invalid();
    return { subject: oneOf(v.subject, subjects), score };
}

export function accountProfile(value: unknown): AccountProfile {
    const v = object(value), preferences = object(v.preferences), consents = object(v.consents);
    const exams = array(v.exams, exam);
    if (new Set(exams.map(item => item.subject)).size !== exams.length) invalid();
    const updatedAt = nullable(v.updatedAt, date);
    if (updatedAt !== null && !updatedAt.includes('T')) invalid();
    return {
        displayName: optionalText(v.displayName, 80),
        city: optionalText(v.city, 120),
        targetYear: year(v.targetYear),
        exams,
        preferences: { theme: oneOf(preferences.theme, themes), notifications: bool(preferences.notifications),
            ...(preferences.notificationRefresh === undefined ? {} : {
                notificationRefresh: oneOf(preferences.notificationRefresh, NOTIFICATION_REFRESH),
            }) },
        consents: { personalData: bool(consents.personalData), notifications: bool(consents.notifications) },
        updatedAt,
    };
}

export function emptyAccountProfile(): AccountProfile {
    return {
        displayName: null,
        city: null,
        targetYear: null,
        exams: [],
        preferences: { theme: 'system', notifications: false },
        consents: { personalData: false, notifications: false },
        updatedAt: null,
    };
}
