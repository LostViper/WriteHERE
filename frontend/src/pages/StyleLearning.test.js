import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { StylePanel, StyleReader } from './StyleLearning';

jest.mock('../utils/api', () => ({ serialRequest: jest.fn() }));

let container, root, onFeedback;
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  onFeedback = jest.fn();
});
afterEach(() => {
  act(() => root.unmount());
  container.remove();
  delete globalThis.IS_REACT_ACT_ENVIRONMENT;
});

function read(items = [], source = 9, versionNotes = true) {
  act(() =>
    root.render(
      <StyleReader
        current={7}
        key={source}
        chapter={{ text: '甲段\n\n乙段\n丙段\n丁段', source }}
        book={{
          id: 'book',
          meta: { genre: '架空历史' },
          head: 12,
          state: {},
          style: { items, versionNotes },
        }}
        catalog={{ preferences: { autoStyle: true } }}
        onFeedback={onFeedback}
      />,
    ),
  );
  return [...container.querySelectorAll('p')];
}

const find = (selector) => container.querySelector(selector);
const dockButton = (label) => find('.wh-selection-dock button[aria-label="' + label + '"]');
function click(el, shiftKey = false) {
  expect(el).not.toBeNull();
  act(() => {
    el.dispatchEvent(new MouseEvent('click', { bubbles: true, shiftKey }));
  });
}

const selected = () => Array.from(container.querySelectorAll('p[aria-pressed="true"]'), (p) => p.textContent);
const note = {
  id: 1,
  chapter: 7,
  anchor: 9,
  paragraph: 1,
  paragraph_end: 2,
  kind: 'note',
  note: '这句留到后面',
  enabled: 1,
};

test('touch selection extends in either direction and adjusts from the first tap', () => {
  const p = read();
  click(p[2]);
  click(dockButton('多选'));
  click(p[0]);
  expect(selected()).toEqual(['甲段', '乙段', '丙段']);
  click(dockButton('喜欢'));
  expect(onFeedback).toHaveBeenCalledWith({
    chapter: 7,
    source: 9,
    paragraph: 0,
    paragraphEnd: 2,
    kind: 'like',
  });
  click(p[3]);
  expect(selected()).toEqual(['丙段', '丁段']);
  click(dockButton('取消选择'));
  expect(selected()).toEqual([]);
  click(p[0]);
  click(dockButton('收藏'));
  expect(onFeedback).toHaveBeenLastCalledWith({ chapter: 7, source: 9, paragraph: 0, kind: 'star' });
});

test('Shift still extends a selection, Escape clears it, and ordinary taps can deselect', () => {
  const p = read();
  click(p[0]);
  click(p[1], true);
  expect(selected()).toEqual(['甲段', '乙段']);
  act(() => {
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
  });
  expect(find('.wh-selection-dock')).toBeNull();
  click(p[2]);
  click(p[2]);
  expect(selected()).toEqual([]);
});

test('collapsed markers show all notes at a start paragraph and allow choosing their individual ranges', () => {
  read([
    note,
    { ...note, id: 2, paragraph_end: null, note: '换个动词' },
    { ...note, id: 3, enabled: 0, note: '忽略' },
  ]);
  expect(container.textContent).not.toContain(note.note);
  expect(container.querySelectorAll('.wh-note-marker')).toHaveLength(1);
  click(find('.wh-note-marker'));
  expect(selected()).toEqual(['乙段', '丙段']);
  expect(container.textContent).toContain(note.note);
  expect(container.textContent).not.toContain('忽略');
  const other = [...container.querySelectorAll('.wh-inline-notes button')].find((el) =>
    el.textContent.includes('换个动词'),
  );
  expect(other).toBeDefined();
  click(other);
  expect(selected()).toEqual(['乙段']);
  click(dockButton('取消选择'));
  expect(container.textContent).not.toContain(note.note);
});

test('a three-to-two paragraph revision does not mark or select the following paragraph', () => {
  read([{ ...note, kind: 'edit', paragraph: 0, paragraph_end: 2, revised: '甲段\n乙段' }]);
  expect(container.querySelectorAll('.wh-annotated')).toHaveLength(2);
  click(find('.wh-note-marker'));
  expect(selected()).toEqual(['甲段', '乙段']);
});

test('a new draft hides old notes even when the passage is unchanged or moved', () => {
  const oldNotes = [
    { ...note, anchor: 7, original: '乙段\n丙段' },
    { ...note, anchor: 7, id: 2, paragraph: 0, paragraph_end: null, original: '丁段' },
    { ...note, anchor: 7, id: 3, paragraph: -1, paragraph_end: null },
  ];
  read(oldNotes, 9);
  expect(find('.wh-note-marker')).toBeNull();
  expect(find('.wh-annotated')).toBeNull();
  expect(find('button[aria-label="批注"]').getAttribute('aria-pressed')).toBe('false');
});

test('restoring a draft shows only its notes, independent of the overall book version', () => {
  const items = [
    { ...note, anchor: 7, original: '乙段\n丙段', note: '初稿批注' },
    { ...note, id: 2, original: '乙段\n丙段', note: '修文批注' },
  ];
  read(items, 9);
  click(find('.wh-note-marker'));
  expect(container.textContent).toContain('修文批注');
  expect(container.textContent).not.toContain('初稿批注');
  read(items, 7);
  expect(find('.wh-selection-dock')).toBeNull();
  click(find('.wh-note-marker'));
  expect(selected()).toEqual(['乙段', '丙段']);
  expect(container.textContent).toContain('初稿批注');
  expect(container.textContent).not.toContain('修文批注');
});

test('the style history identifies the manuscript version for each chapter note', () => {
  const items = [
    { ...note, book: 'book', number: 1, title: '一颗牙', anchor: 7 },
    { ...note, book: 'book', number: 1, title: '一颗牙', id: 2, anchor: 9 },
  ];
  act(() =>
    root.render(
      <StylePanel book={{ id: 'book', style: { items } }} catalog={{ preferences: { autoStyle: true } }} />,
    ),
  );
  const rows = container.querySelectorAll('.wh-evidence');
  expect(rows[0].textContent).toContain('正文版本 7');
  expect(rows[1].textContent).toContain('正文版本 9');
});

test('a whole-chapter note cannot be used as the start of a Shift selection', () => {
  const p = read([{ ...note, paragraph: -1, paragraph_end: null }]);
  click(find('.wh-reader-feedback .wh-note-marker'));
  expect(container.textContent).toContain(note.note);
  click(p[2], true);
  expect(selected()).toEqual(['丙段']);
  click(dockButton('喜欢'));
  expect(onFeedback).toHaveBeenCalledWith({ chapter: 7, source: 9, paragraph: 2, kind: 'like' });
});

test('copying native text does not activate a paragraph selection', () => {
  const p = read();
  const selection = window.getSelection();
  selection.selectAllChildren(p[0]);
  try {
    click(p[0]);
    expect(find('.wh-selection-dock')).toBeNull();
    expect(selection.toString()).toEqual('甲段');
  } finally {
    selection.removeAllRanges();
  }
});

test('a reader note defaults to this version with an explicit choice for future learning', () => {
  click(read()[0]);
  click(dockButton('批注'));
  const select = document.querySelector('.wh-modal select');
  expect(select.value).toBe('version');
  expect(document.querySelector('.wh-modal').textContent).toContain('不参与文风学习');
  act(() => {
    select.value = 'book';
    select.dispatchEvent(new Event('change', { bubbles: true }));
  });
  expect(select.value).toBe('book');
  expect(document.querySelector('.wh-modal').textContent).not.toContain('不参与文风学习');
});

test('an older service cannot inadvertently learn a private note', () => {
  click(read([], 9, false)[0]);
  click(dockButton('批注'));
  const modal = document.querySelector('.wh-modal');
  expect(modal.textContent).toContain('重启');
  expect(modal.querySelector('button.wh-primary').disabled).toBe(true);
  const select = modal.querySelector('select');
  act(() => {
    select.value = 'book';
    select.dispatchEvent(new Event('change', { bubbles: true }));
  });
  expect(modal.querySelector('button.wh-primary').disabled).toBe(false);
});
