// Run after all lifecycle and cache tests, both against source and the compiled watch page.
view.onShow()
advance(27700)
assert.match(view.picture,/interrupted-/,'unanswered initial connection')
for(const skin of [0,1,2,4,5,6,7,8]){
  const dir=skin===0?'frames':'theme'+(skin<3?skin:skin-1)
  for(const state of ['waiting','thinking','working','done','idle','interrupted']){
    socket.onmessage({data:{state,skin}})
    assert.equal(messages.at(-1).build,manifest.versionCode)
    assert.equal(messages.at(-1).skin,skin)
    assert.equal(messages.at(-1).state,state)
    assert.ok(view.picture.startsWith('/common/'+dir+'/'+state+'-'),view.picture)
    assert.equal(messages.at(-1).light,'held')
    advance(325)
  }
}
socket.onmessage({data:{state:'idle',skin:8}})
socket.onclose()
assert.match(view.picture,/theme7\/interrupted-/)
advance(10000)
socket.onmessage({data:{state:'working',skin:5}})
assert.match(view.picture,/theme4\/working-/)
advance(26001)
assert.match(view.picture,/theme4\/interrupted-/)
socket.onmessage({data:{state:'idle',skin:0}})
assert.match(view.picture,/frames\/idle-/)
view.onHide()
assert.equal(queue.size,0)
console.log('PASS 8 stock slots x 6 states, first contact timeout, disconnect, silent loss, recovery')
