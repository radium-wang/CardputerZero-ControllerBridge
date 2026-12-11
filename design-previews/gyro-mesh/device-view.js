/* Device canvas adapter shared by the simulator and the standalone receiver page. */
(() => {
  'use strict';

  function install(readModel) {
    const renderer = window.ControllerMesh;
    const cache = new Map();
    const requests = new WeakMap();

    function open(source) {
      return source?.parts ? source : renderer.open(source);
    }

    function getModel(id) {
      if (!cache.has(id)) {
        const source = readModel(id);
        const model = typeof source?.then === 'function'
          ? Promise.resolve(source).then(open).then(value => {
              cache.set(id, value);
              return value;
            })
          : open(source);
        cache.set(id, model);
      }
      return cache.get(id);
    }

    function paint(canvas, model, {quaternion, group}) {
      const {width, height} = canvas;
      if (!width || !height) return;
      const pixels = renderer.render(model, width, height, {quaternion, group, device: true});
      canvas.getContext('2d').putImageData(new ImageData(pixels, width, height), 0, 0);
    }

    function draw(canvas, id, quaternion, {side} = {}) {
      const group = id === 'joycon' ? {left: 'JoyCon_L', right: 'JoyCon_R'}[side] : undefined;
      const model = getModel(id);
      const previous = requests.get(canvas);
      const frame = {model, quaternion, group};
      requests.set(canvas, frame);
      if (typeof model.then !== 'function') {
        paint(canvas, model, frame);
        return;
      }
      // Reuse the latest pose for the canvas if sensor events arrive during unpacking.
      if (previous?.model === model) return;
      model.then(ready => {
        const latest = requests.get(canvas);
        if (latest?.model !== model) return;
        paint(canvas, ready, latest);
        document.dispatchEvent(new CustomEvent('ds-gyro-frame'));
      }).catch(error => console.error('Unable to draw controller model:', error));
    }

    window.dsGyroMeshView = {draw};
  }

  window.dsInstallGyroMeshView = install;
})();
