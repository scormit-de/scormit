// Formen aus schema/course.schema.json und api/openapi.yaml.

export type Role = 'owner' | 'editor' | 'viewer';

export interface Block {
  id: string;
  type: string;
  rev: number;
  hidden?: boolean;
  requiresCompletion?: boolean;
  data: Record<string, unknown>;
}

export interface Lesson {
  id: string;
  title: string;
  gateAfter?: boolean;
  blocks: Block[];
}

export interface CourseDoc {
  schemaVersion: number;
  id: string;
  revision: number;
  title: string;
  description?: string;
  language: string;
  settings: { navigation: string; completion: string; passingScore: number };
  theme: { primaryColor: string; font: string; logo?: string };
  lessons: Lesson[];
}

export interface CourseEnvelope {
  role: Role;
  course: CourseDoc;
}

export interface BlockEnvelope {
  lessonId: string;
  position: number;
  block: Block;
  courseRevision: number;
}

export interface CourseSummary {
  id: string;
  title: string;
  role: Role;
  revision: number;
  lessonCount: number;
  updatedAt: string;
  latestVersion: number | null;
}

export interface TrashedCourse {
  id: string;
  title: string;
  lessonCount: number;
  deletedAt: string;
  purgeAt: string;
}

export interface Problem {
  severity: 'error' | 'warning' | 'info';
  code: string;
  message: string;
  lessonId?: string;
  blockId?: string;
  field?: string;
}

export interface VersionMeta {
  number: number;
  note: string | null;
  createdBy: string;
  createdAt: string;
  source: string;
  gitCommit: string | null;
}

export interface Member {
  userId: number;
  name: string;
  email: string;
  role: Role;
}

export interface MediaInfo {
  ref: string;
  mime: string;
  bytes: number;
  width: number | null;
  height: number | null;
}

export const ROLE_LABEL: Record<Role, string> = {
  owner: 'Besitzer:in',
  editor: 'Mitautor:in',
  viewer: 'Ansehen',
};

export const TYPE_LABEL: Record<string, string> = {
  text: 'Text',
  image: 'Bild',
  choice: 'Auswahlfrage',
  gapfill: 'Lückentext',
  h5p: 'H5P-Inhalt',
  media: 'Video oder Audio',
  math: 'Formel',
  accordion: 'Akkordeon',
  match: 'Zuordnen',
  sort: 'Reihenfolge',
};

export const TYPE_ICON: Record<string, string> = {
  text: 'bi-text-paragraph',
  image: 'bi-image',
  choice: 'bi-ui-radios',
  gapfill: 'bi-input-cursor-text',
  h5p: 'bi-puzzle',
  media: 'bi-play-btn',
  math: 'bi-calculator',
  accordion: 'bi-chevron-bar-expand',
  match: 'bi-arrow-left-right',
  sort: 'bi-sort-numeric-down',
};

/** Blocktypen, die der Editor bearbeiten kann (H5P folgt in Stufe 5). */
export const EDITABLE_TYPES = ['text', 'image', 'media', 'math', 'accordion', 'choice', 'gapfill', 'match', 'sort'];
