export const EXAM_SUBJECTS = [
  ['russian', 'Русский язык'],
  ['math', 'Математика (профильная)'],
  ['informatics', 'Информатика'],
  ['physics', 'Физика'],
  ['chemistry', 'Химия'],
  ['biology', 'Биология'],
  ['history', 'История'],
  ['geography', 'География'],
  ['social', 'Обществознание'],
  ['literature', 'Литература'],
  ['foreign', 'Иностранный язык'],
] as const;

export type ExamSubject = typeof EXAM_SUBJECTS[number][0];

export const subjectTitle = (subject: string) =>
  EXAM_SUBJECTS.find(([key]) => key === subject)?.[1] ?? subject;
