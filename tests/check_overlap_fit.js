const assert = require('node:assert/strict');

global.window = global;
require('../web/board-plane.js');
require('../web/board-quad-proposals.js');
require('../web/board-overlap-fit.js');

const {rectangle} = boardQuadProposals;
const {sameCard,shadows,mask,fit} = boardOverlapFit;
const {joinFragments} = boardPlaneGeometry;
const truth = rectangle([280,180,100,100*88/63]);
const occluder = rectangle([230,165,100,100*88/63]);
const hint = rectangle([291,175,100,100*88/63]);
const plane = [.01,0,0,0,.01,0,0,0,1];

assert(sameCard(truth,truth.slice(2).concat(truth.slice(0,2))));
assert(sameCard(truth,rectangle([274,185,103,141])));
assert(!sameCard(truth,occluder));
assert(!sameCard(truth,rectangle([298,180,100,100*88/63])));
assert.deepEqual(shadows(hint,[occluder,hint]),[occluder]);

const covered = mask([occluder]);
assert(covered(331,230,2));
assert(!covered(334,230,2));
assert(!covered(375,230,2));

function edgeEvidence(quad,ignore) {
  return quad.map((a,i) => {
    const b = quad[(i+1)%4], c = truth[i], d = truth[(i+1)%4];
    const vertical = i%2 === 1;
    const [normal,tangent] = vertical ? [0,1] : [1,0];
    let count = 0;
    for (let j=0; j<16; j++) {
      const t = .10 + .80*j/15;
      const point = a.map((value,k) => value+(b[k]-value)*t);
      if (ignore?.(...point,3)) continue;
      if (Math.abs(point[normal]-c[normal]) <= 3 &&
          point[tangent] >= Math.min(c[tangent],d[tangent]) &&
          point[tangent] <= Math.max(c[tangent],d[tangent])) count++;
    }
    return count/16;
  });
}

const recovered = fit(hint,plane,[640,480],edgeEvidence,covered);
assert(recovered);
assert(recovered.quad.every(([x,y],i) => Math.hypot(x-truth[i][0],y-truth[i][1]) < 7));
assert.equal(recovered.visible[0],0);
assert.equal(recovered.visible[1],1);
assert.equal(fit(hint,plane,[640,480],() => [0,0,0,0],covered),null);
assert.equal(fit(hint,null,[640,480],edgeEvidence,covered),null);

const fragments = [{a:[.28,0],b:[.86,0]}, {a:[0,1.27],b:[0,.37]}];
const quads = [];
joinFragments(fragments,quad => quads.push(quad));
const expected = rectangle([0,0,1,88/63]);
assert(quads.some(quad => boardQuadProposals.iou(quad,expected) > .99));
joinFragments([{a:[-.5,0],b:[.5,0]}, {a:[0,-.7],b:[0,.7]}],
  () => assert.fail('Crossing through both lines is not a card corner'));
console.log('Card pairing, masked overlap fit, and interrupted edge joining verified.');
