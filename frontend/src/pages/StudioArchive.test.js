import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { serialRequest } from '../utils/api';
import StudioArchive from './StudioArchive';

jest.mock('../utils/api', () => ({ serialRequest: jest.fn() }));

let container, root;
const changes = { added: [], removed: [] };
const quote = '异村的水磨转了起来。';
const page = {
  id: 3,
  number: 2,
  title: '交付',
  volume: 1,
  event: '异地交付',
  records: [],
  known: {},
  introduced: [],
  threads: changes,
  resources: changes,
  volumeEnd: { quote, detail: '匠人完成复造' },
};
const book = { id: 'tang', head: 3 };
const data = {
  base: [],
  pages: [page],
  bible: {
    volume: 1,
    arc: ['借水'],
    volumes: [{ name: '借水', budget: [2, 6], finish: '异地复造' }],
    threads: ['余款'],
    resources: ['水磨'],
    cast: {},
  },
  threadRecords: [
    {
      name: '余款',
      status: 'advance',
      history: [{ version: 3, chapter: 2, action: 'advance', detail: '尚欠一半', quote }],
    },
    {
      name: '试转',
      status: 'resolve',
      history: [{ version: 3, chapter: 2, action: 'resolve', detail: '试转完成', quote }],
    },
    { name: '老约', status: 'archived', history: [{ version: 3, chapter: 2, action: 'archived' }] },
  ],
};
beforeEach(async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  jest.spyOn(window, 'scrollTo').mockImplementation(() => {});
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  serialRequest.mockResolvedValue(data);
  await act(async () =>
    root.render(<StudioArchive book={book} chapters={[page]} current={3} onRead={jest.fn()} />),
  );
});
afterEach(() => {
  act(() => root.unmount());
  container.remove();
  jest.restoreAllMocks();
  delete globalThis.IS_REACT_ACT_ENVIRONMENT;
});
function choose(label) {
  const button = [...container.querySelectorAll('button')].find((b) => b.textContent === label);
  expect(button).toBeDefined();
  act(() => button.click());
}
test('thread progress, resolutions and old list removals are distinct and sourced', () => {
  choose('资源伏笔');
  expect(container.textContent).toContain('尚欠一半');
  expect(container.textContent).toContain(quote);
  choose('已回收');
  expect(container.textContent).toContain('试转完成');
  expect(container.textContent).not.toContain('老约');
  choose('旧稿移出');
  expect(container.textContent).toContain('老约');
  expect(container.textContent).not.toContain('试转完成');
  choose('在用资源');
  expect(container.textContent).toContain('水磨');
});
test('the outline shows the volume acceptance evidence from the checked chapter', () => {
  choose('全书规划');
  expect(container.textContent).toContain('匠人完成复造');
  expect(container.textContent).toContain(quote);
});

test('the legacy archive still shows active threads before the service restarts', async () => {
  serialRequest.mockResolvedValueOnce({ ...data, threadRecords: undefined });
  await act(async () =>
    root.render(
      <StudioArchive book={{ ...book, head: 4 }} chapters={[page]} current={3} onRead={jest.fn()} />,
    ),
  );
  choose('资源伏笔');
  expect(container.textContent).toContain('余款');
});
