/** Lossless field builder over the API's existing JSON example templates. */
export type FieldKind = 'text' | 'number' | 'boolean' | 'list' | 'group' | 'records' | 'custom';
export interface OutputField {
  id: string; name: string; kind: FieldKind; enabled: boolean;
  example: unknown; children: OutputField[];
}
let nextId = 0;
const isObject = (value: unknown): value is Record<string, unknown> => value !== null && typeof value === 'object' && !Array.isArray(value);
export function newField(name = '', example: unknown = null): OutputField {
  let kind: FieldKind = 'text';
  if (isObject(example)) kind = Object.keys(example).length ? 'group' : 'custom';
  else if (Array.isArray(example)) {
    kind = example.length === 1 && isObject(example[0]) && Object.keys(example[0]).length ? 'records'
      : example.length === 1 && example[0] === null ? 'list' : 'custom';
  } else if (typeof example === 'number') kind = 'number';
  else if (typeof example === 'boolean') kind = 'boolean';
  return { id: `field-${++nextId}`, name, kind, enabled: true, example,
    children: kind === 'group' ? fieldsFromTemplate(example as Record<string, unknown>)
      : kind === 'records' ? fieldsFromTemplate((example as Record<string, unknown>[])[0]) : [] };
}
export function fieldsFromTemplate(template: Record<string, unknown>): OutputField[] {
  return Object.entries(template).map(([name, value]) => newField(name, value));
}
export function changeFieldKind(field: OutputField, kind: FieldKind): OutputField {
  if (kind === field.kind) return field;
  const example = kind === 'number' ? 0 : kind === 'boolean' ? false : kind === 'list' ? [null]
    : kind === 'group' ? {} : kind === 'records' ? [{}] : null;
  return { ...field, kind, example, children: (kind === 'group' || kind === 'records') ? field.children : [] };
}
export function templateFromFields(fields: OutputField[], depth = 0): Record<string, unknown> {
  const selected = fields.filter(field => field.enabled);
  if (!selected.length) throw new Error(depth ? 'Add or enable at least one field inside each selected group.' : 'Add or enable at least one output field.');
  const names = new Set<string>();
  const entries = selected.map(field => {
    if (!field.name.trim()) throw new Error('Give every enabled field a name.');
    if (names.has(field.name)) throw new Error(`The field “${field.name}” appears twice in the same group.`);
    if (!depth && field.name === 'error') throw new Error('The field name “error” is reserved.');
    names.add(field.name);
    const value = field.kind === 'group' ? templateFromFields(field.children, depth + 1)
      : field.kind === 'records' ? [templateFromFields(field.children, depth + 1)] : field.example;
    return [field.name, value];
  });
  // Object.fromEntries also preserves literal keys such as __proto__ safely.
  return Object.fromEntries(entries);
}
export function countTemplateFields(template: Record<string, unknown>): number {
  function count(value: unknown): number {
    if (isObject(value)) return Object.values(value).reduce<number>((total, child) => total + count(child), 0);
    if (Array.isArray(value)) return count(value[0]);
    return 1;
  }
  return count(template);
}

export function parseTemplate(text: string): Record<string, unknown> {
  if (text.length > 20000) throw new Error('Template must be smaller than 20,000 characters.');
  const template = JSON.parse(text);
  if (!template || Array.isArray(template) || typeof template !== 'object' || !Object.keys(template).length) {
    throw new Error('Use a non-empty JSON object as the template.');
  }
  if ('error' in template) throw new Error('The top-level key “error” is reserved for pipeline errors.');
  function check(value: unknown, depth: number) {
    if (depth > 10) throw new Error('Template nesting must not exceed 10 levels.');
    if (Array.isArray(value)) {
      if (value.length !== 1) throw new Error('Each list needs one example item, such as [null] or [{"name": null}].');
      check(value[0], depth + 1);
    } else if (value !== null && typeof value === 'object') {
      Object.values(value).forEach(v => check(v, depth + 1));
    }
  }
  check(template, 0);
  return template;
}

