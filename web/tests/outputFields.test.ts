import { strict as assert } from 'node:assert';
import { test } from 'node:test';
import { changeFieldKind, countTemplateFields, fieldsFromTemplate, newField, parseTemplate, templateFromFields } from '../src/outputFields.ts';

test('existing nested templates round-trip without losing example types or custom arrays', () => {
  const template = { patient: { name: null, age: 34 }, medications: [{ name: null, dose: 'example', active: false }], flags: [true], matrix: [[0]], tags: [null] };
  assert.deepEqual(templateFromFields(fieldsFromTemplate(template)), template);
  assert.equal(countTemplateFields(template), 8);
});

test('disabling fields omits them while retaining the editable definition', () => {
  const fields = fieldsFromTemplate({ patient: { name: null, age: 0 }, notes: null });
  fields[0].children[1].enabled = false;
  fields[1].enabled = false;
  assert.deepEqual(templateFromFields(fields), { patient: { name: null } });
  fields[0].children[1].enabled = true;
  fields[1].enabled = true;
  assert.deepEqual(templateFromFields(fields), { patient: { name: null, age: 0 }, notes: null });
});

test('invalid names and empty selections cannot silently drop or overwrite fields', () => {
  assert.throws(() => templateFromFields([newField()]), /name/);
  assert.throws(() => templateFromFields([newField('age'), newField('age')]), /twice/);
  assert.throws(() => templateFromFields([newField('error')]), /reserved/);
  assert.throws(() => templateFromFields([]), /at least one/);
  assert.throws(() => templateFromFields([changeFieldKind(newField('patient'), 'group')]), /inside/);
});

test('field types produce the backend example schema and preserve nested fields when grouping', () => {
  const field = newField('age');
  assert.deepEqual(templateFromFields([changeFieldKind(field, 'number')]), { age: 0 });
  assert.deepEqual(templateFromFields([changeFieldKind(field, 'boolean')]), { age: false });
  assert.deepEqual(templateFromFields([changeFieldKind(field, 'list')]), { age: [null] });
  const group = newField('medications', { name: null, dose: null });
  assert.deepEqual(templateFromFields([changeFieldKind(group, 'records')]), { medications: [{ name: null, dose: null }] });
});

test('literal object keys round-trip safely', () => {
  const template = JSON.parse('{"__proto__":null,"constructor":{"name":null}}');
  const output = templateFromFields(fieldsFromTemplate(template));
  assert.deepEqual(output, template);
  assert.equal(Object.getPrototypeOf(output), Object.prototype);
});


test('advanced empty object shapes remain intact when the builder does not expose their contents', () => {
  const template = { metadata: {}, rows: [{}] };
  assert.deepEqual(templateFromFields(fieldsFromTemplate(template)), template);
});

test('JSON editor validation matches the supported example-template rules', () => {
  assert.deepEqual(parseTemplate('{"patient":{"name":null},"items":[null]}'), { patient: { name: null }, items: [null] });
  assert.throws(() => parseTemplate('{}'), /non-empty/);
  assert.throws(() => parseTemplate('{"items":[]}'), /one example/);
  assert.throws(() => parseTemplate('{"error":null}'), /reserved/);
});
