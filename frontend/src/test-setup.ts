import '@testing-library/jest-dom';

declare global {
  // eslint-disable-next-line no-var
  var jsdom: { window: Window };
}

// Node 25+ ships its own localStorage global, which is undefined unless Node is started
// with --localstorage-file, and it shadows the one vitest copies over from jsdom.
if (globalThis.localStorage === undefined) {
  Object.defineProperty(globalThis, 'localStorage', {
    value: globalThis.jsdom.window.localStorage,
    configurable: true,
  });
}
