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

// jsdom has no Blob.arrayBuffer, which every browser the app supports does have.
if (!Blob.prototype.arrayBuffer) {
  Blob.prototype.arrayBuffer = function readBlobAsArrayBuffer(this: Blob) {
    return new Promise<ArrayBuffer>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result as ArrayBuffer);
      reader.onerror = () => reject(reader.error);
      reader.readAsArrayBuffer(this);
    });
  };
}
