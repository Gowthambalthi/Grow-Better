// flowWorker-DVtMT8rQ.js
// OffscreenCanvas displacement animation worker for Smart Money Board
self.onmessage = function(e) {
  const data = e.data;
  if (!data) return;
  if (data.type === 'init') {
    // Worker initialized with offscreen canvas
    self.canvas = data.canvas;
    self.dpr = data.dpr || 1;
    self.W = data.W || 800;
    self.H = data.H || 600;
  }
};
