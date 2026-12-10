import { describe, expect, it } from 'vitest';
import { boardOutline, insideOutline, edgeObstacles } from '../scripts/board-outline.mjs';
import { planTrace } from '../scripts/route-planner.mjs';

const poly = (id,path,width=0) => ({id,path,width,layer:11,type:'POLY',kind:'BOARD_OUTLINE'});
const loop = (id,points) => poly(id,[...points[0],'L',...points.slice(1).flat(),...points[0]]);
const square = [[0,0],[200,0],[200,200],[0,200]];
const squareEdges = square.map(([x,y],i) => poly('e'+i,[x,y,'L',...square[(i+1)%4]],4+i));

describe('native board contours', () => {
  it('joins unordered, reversed native LINE and POLY edges, and packed L vertices', () => {
    const edges = [squareEdges[2],{...squareEdges[0],kind:'NORMAL'},squareEdges[3],{...squareEdges[1],type:'LINE',path:[200,200,'L',200,0]}];
    expect(boardOutline(edges)).toMatchObject({kind:'rectangle',width:7,left:0,right:200,bottom:0,top:200});
    expect(boardOutline([loop('e',square)])).toMatchObject({kind:'rectangle',width:0});
  });

  it.each([
    ['open contour',squareEdges.slice(0,3)],
    ['microscopic opening',[...squareEdges.slice(0,3),poly('d',[0,200,'L',0,.000001])]],
    ['hole',[loop('outer',square),loop('inner',[[10,10],[20,10],[20,20],[10,20]])]],
    ['branch',[...squareEdges,poly('branch',[0,0,'L',40,40])]],
    ['self-crossing contour',[loop('x',[[0,0],[200,200],[0,200],[200,0]])]],
    ['touch at an edge interior',[loop('u',[[0,0],[200,0],[200,200],[80,0],[0,200]])]],
    ['double back on a side',[loop('b',[[0,0],[150,0],[100,0],[200,200],[0,200]])]],
    ['unknown cutout record',[loop('outer',square),{...poly('hole',['CIRCLE',100,100,3]),kind:'CUTOUT'}]],
    ['cubic path',[poly('c',[0,0,'C',30,100,50,20,200,0,'L',0,0])]],
    ['unmodeled sweep',[poly('arc',[0,0,'ARC',270,20,20,'L',0,20,0,0])]],
    ['arc with unproven envelope',[poly('arc',[0,0,'ARC',90,20,30,'L',0,30,0,0])]],
    ['arc envelope intersects adjacent edge interior',[poly('arc',[0,0,'ARC',90,20,20,'L',20,10,40,10,40,-20,0,-20,0,0])]],
    ['non-finite coordinate',[poly('n',[0,0,'L',NaN,3,20,0,0,0])]],
    ['over-precision coordinate',[poly('n',[0,0,'L',100.00000001,3,20,0,0,0])]],
    ['extra rectangle',[loop('a',square),poly('b',['R',1,2,3,4,0,0])]],
    ['unverified native rotation',[poly('r',['R',-80,100,200,120,45,12])]],
    ['overlapping corner radii',[poly('r',['R',-80,100,200,120,0,61])]],
    ['negative radius',[poly('r',['R',-80,100,200,120,0,-1])]],
    ['alternate eight-field R encoding',[poly('r',['R',-80,100,200,120,0,1,12])]],
  ])('rejects %s', (_label,shapes) => expect(boardOutline(shapes)).toBeUndefined());

  it('routes around a concave notch even when both endpoints and the straight shortcut are in the overall bbox', () => {
    const outline = boardOutline([loop('edge',[[0,0],[300,0],[300,180],[180,180],[180,75],[120,75],[120,180],[0,180]])]);
    const start={x:60,y:120}, end={x:240,y:120};
    expect(insideOutline(start,outline)).toBe(true);
    expect(insideOutline({x:150,y:120},outline)).toBe(false);
    const solve = bounds => planTrace({start,end,bounds,widthMil:8,clearanceMil:3,gridMil:10,maxStates:20000,
      obstacles:edgeObstacles(outline,10,3)});
    expect(solve({left:15,right:285,bottom:95,top:165}).status).toBe('blocked');
    const path=solve({left:15,right:285,bottom:20,top:165});
    expect(path.status).toBe('planned');
    // The closed envelopes include a 10 mil edge clearance and 4 mil half-width.
    expect(Math.min(...path.points.map(p=>p.y))).toBeLessThan(61);
  });

  it('keeps the entire 90-degree fillet envelope clear, including the part inside the chord', () => {
    const boundary = poly('e',[20,0,'L',180,0,'ARC',90,200,20,'L',200,180,'ARC',90,180,200,
      'L',20,200,'ARC',90,0,180,'L',0,20,'ARC',90,20,0]);
    const outline=boardOutline([boundary]);
    expect(outline.kind).toBe('contour-with-edge-boxes');
    expect(insideOutline({x:100,y:100},outline)).toBe(true);
    const solve = start => planTrace({ start,end:{x:100,y:100}, bounds:{left:0,right:200,bottom:0,top:200},
      widthMil:4,clearanceMil:1,gridMil:5,maxStates:20000,obstacles:edgeObstacles(outline,6,1) });
    expect(solve({x:15,y:15}).status).toBe('blocked');
    expect(solve({x:35,y:35}).status).toBe('planned');
  });

  it('computes rounded R membership in PCB coordinates and reserves all four corner envelopes', () => {
    const outline=boardOutline([poly('rim',['R',-80,100,200,120,0,30],4)]);
    expect(outline).toMatchObject({kind:'rounded-rectangle', left:-80,right:120,top:100,bottom:-20,radius:30});
    for (const [cx,cy,sx,sy] of [[-50,70,-1,1],[90,70,1,1],[-50,10,-1,-1],[90,10,1,-1]]) {
      for (const [delta,expected] of [[25,false],[20,true]]) {
        expect(insideOutline({x:cx+sx*delta,y:cy+sy*delta},outline)).toBe(expected);
      }
    }
    const obstacles=edgeObstacles(outline,8,3);
    expect(obstacles).toHaveLength(4);
    expect(obstacles[0].bbox).toEqual({left:-87,right:-43,bottom:-27,top:17});
    const solve = (start,end) => planTrace({ start, end, widthMil:4, clearanceMil:3, gridMil:2,
      bounds:{left:-70,bottom:-10,right:110,top:90}, obstacles, directOnly:true });
    expect(solve({x:-65,y:30},{x:-35,y:0}).status).toBe('blocked');
    expect(solve({x:0,y:20},{x:0,y:60}).status).toBe('planned');
  });

  it('keeps a tangent out and conservatively blocks corner paths, including a half-height fillet', () => {
    const outline = boardOutline([poly('capsule',['R',0,100,200,100,0,50])]);
    // The 30-40-50 triangle is exactly on the top-left circular boundary.
    expect(insideOutline({x:20,y:90},outline)).toBe(false);
    expect(insideOutline({x:21,y:90},outline)).toBe(true);
    const obstacles=edgeObstacles(outline,0,0);
    const along=(start,end)=>planTrace({start,end,bounds:{left:0,bottom:0,right:200,top:100},
      obstacles,directOnly:true,widthMil:2,clearanceMil:0});
    expect(along({x:25,y:80},{x:100,y:80}).status).toBe('blocked');
    expect(along({x:60,y:50},{x:140,y:50}).status).toBe('planned');
    const plain=boardOutline([poly('plain',['R',0,100,200,100,0,0])]);
    expect(plain.kind).toBe('rectangle');
    expect(edgeObstacles(plain,0,0)).toEqual([]);
  });
});
