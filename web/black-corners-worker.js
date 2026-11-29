self.window = self;
importScripts('live.js','card-region.js','data/board-box-verifier.js','board-plane.js',
  'board-boxes.js','board-quad-proposals.js','board-hybrid.js','board-overlap-fit.js',
  'data/black-corner-config.js','outline-quality.js','black-board-detector.js');

const frame = new OffscreenCanvas(1,1);
const context = frame.getContext('2d',{willReadFrequently:true});

self.onmessage = async ({data:{pixels,width,height,mode}}) => {
  try {
    if (frame.width !== width) frame.width = width;
    if (frame.height !== height) frame.height = height;
    const image = new ImageData(new Uint8ClampedArray(pixels),width,height);
    context.putImageData(image,0,0);
    const boxes = await blackBoardDetect(frame,{mode,cutoff:.04});
    self.postMessage({boxes});
  } catch (error) {
    self.postMessage({error:String(error.message || error)});
  }
};
