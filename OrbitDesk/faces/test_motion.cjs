'use strict'
const test=require('node:test')
const assert=require('node:assert/strict')
const {createHash}=require('node:crypto')
const art=require('./eye-motion.cjs')
const names=['amber-cat','tidal-byte','sprout-glow','neon-fault','code-rain','luma-pupil','prompt-cursor']
test('the seven new designs use black negative space and only eyes and mouths',()=>{
  assert.deepEqual(art.skins.map(x=>x[0]),names)
  assert.deepEqual(art.states,['idle','thinking','working','waiting','done','interrupted'])
  let size=0
  for(const id of names){
    const distinct=new Set()
    for(const state of art.states){
      const cycle=new Set()
      for(let n=0;n<8;n++){
        const img=art.frame(id,state,n)
        assert.equal(img.length,490*192*3)
        let lit=0,edge=0
        for(let i=0;i<img.length;i+=3){
          if(!img[i] && !img[i+1] && !img[i+2])continue
          const x=i/3%490,y=Math.floor(i/1470)
          if(x<74||x>416||y<16||y>176)edge++
          lit++
        }
        const who=id+' '+state+' '+n
        assert.ok(lit>280 && lit<22200,who+' ink='+lit)
        assert.equal(edge,0,who)
        const hash=createHash('sha256').update(img).digest('hex')
        if(!n)distinct.add(hash)
        cycle.add(hash)
        const png=art.png(img,490,192,true)
        assert.ok(png.length<=28672,who)
        assert.equal(png.readUInt32BE(16),192)
        assert.equal(png.readUInt32BE(20),490)
        size+=png.length
      }
      assert.ok(cycle.size>=4,id+' '+state+' frames '+cycle.size)
    }
    assert.equal(distinct.size,6,id)
  }
  assert.ok(size<1120000,'art budget '+size)
})
test('invalid state or index is rejected before drawing',()=>{
  for(const a of [['bad','done',0],['amber-cat','no',0],['amber-cat','done',8],['amber-cat','done',-1]])
    assert.throws(()=>art.frame(...a),/frame/)
})
