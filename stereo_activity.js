// Curated structures and RDKit-assigned CIP labels are embedded at build time.
const STEREO_PAIRS = __STEREO_JSON__;
let stereoQueue = [], stereoIndex = 0, stereoChoice = null, stereoAnswered = false;
let stereoAssisted = false, stereoRevealed = false, stereoScore = 0, stereoComplete = false;
const stereoEl = id => document.getElementById('stereo-' + id);
// Which exercise set each practice level draws from (see stereo.py).
const STEREO_LEVEL_SETS = {1:'one', 2:'one', 3:'two', 4:'ring', 5:'alkene', 6:'meso'};
const STEREO_HINTS = {
  one: 'Compare each numbered center with its counterpart. Assign priorities and orient the lowest-priority group away before comparing R/S. Rotating a drawing preserves configuration.',
  two: 'Compare each numbered center with its counterpart. Assign priorities and orient the lowest-priority group away before comparing R/S. Rotating a drawing preserves configuration.',
  ring: 'Assign R or S to each numbered center in both structures. In a ring, changing just one of two centers switches the groups between cis (same face) and trans (opposite faces).',
  alkene: 'For a double bond, find the higher-priority group on each carbon. Same side = Z; opposite sides = E. E/Z uses priorities, so it can disagree with cis/trans. A mirror image changes R/S but never E/Z.',
  meso: 'Look for an internal mirror plane; you may need to imagine rotating about the central bond to see it. A meso compound has stereocenters but is identical to its own mirror image, so flipping every center gives back the same molecule.',
};
const STEREO_DETAILS = {
  Identical: 'Both structures have the same connectivity and configuration. Rotating a drawing does not change the molecule.',
  Enantiomers: 'Every stereocenter has opposite configuration. These are non-superimposable mirror images.',
  Diastereomers: 'They are stereoisomers but not mirror images, so they are diastereomers.',
};
function stereoDetail(p){
  if(p.set === 'meso'){
    const forms = `${p.name} has only ${p.isomers} stereoisomers, not 2² = 4: the (R,R) and (S,S) enantiomers and one meso form.`;
    if(p.relation === 'Identical' && p.mesoA) return `Both structures are the meso form. Its two halves are mirror images of each other (one center is R, the other S), so the molecule has an internal mirror plane and is identical to its own mirror image: inverting both centers gives back the same molecule. ${forms}`;
    if(p.relation === 'Identical') return `${STEREO_DETAILS.Identical} ${forms}`;
    if(p.relation === 'Enantiomers') return `These are the (R,R) and (S,S) forms: non-superimposable mirror images. Neither has an internal mirror plane. ${forms}`;
    return `One structure is the meso form and the other is chiral (R,R or S,S). They are stereoisomers but not mirror images, so they are diastereomers. ${forms}`;
  }
  if(p.set === 'alkene'){
    if(p.relation === 'Enantiomers') return 'The stereocenter has opposite configuration and the double bond keeps the same E/Z geometry, because reflection never changes E/Z. These are mirror images: enantiomers.';
    if(p.relation === 'Diastereomers') return 'The double bond geometry differs (E vs Z). E/Z isomers are not mirror images, so they are diastereomers.';
  }
  if(p.set === 'ring' && p.relation === 'Diastereomers') return 'Only one of the two ring centers changed, which switches the groups between cis and trans. Cis and trans isomers are diastereomers.';
  if(p.relation === 'Diastereomers') return 'Some, but not all, numbered centers have opposite configurations. These are diastereomers.';
  return STEREO_DETAILS[p.relation];
}
function stereoStart(){
  const set = STEREO_LEVEL_SETS[stereoEl('level').value];
  stereoQueue = shuffle(STEREO_PAIRS.filter(p => p.set === set));
  stereoIndex = 0; stereoScore = 0; stereoComplete = false;
  stereoRender();
}
function stereoDraw(){
  const p = stereoQueue[stereoIndex];
  const n = p.elements.length;
  const described = n ? `, ${n} numbered stereo element${n === 1 ? '' : 's'}` : '';
  stereoEl('pair').innerHTML = ['A','B'].map(side => `<figure><figcaption>Structure ${side}</figcaption><div role="img" aria-label="Structure ${side}${described}">${p[stereoRevealed ? 'reveal'+side : side.toLowerCase()]}</div></figure>`).join('');
}
function stereoRender(){
  stereoChoice = null; stereoAnswered = false; stereoAssisted = false; stereoRevealed = false;
  const p = stereoQueue[stereoIndex];
  stereoEl('status').textContent = `Pair ${stereoIndex+1} of ${stereoQueue.length} · ${stereoScore} classifications correct without hints`;
  stereoEl('stem').textContent = 'How are these two structures related?';
  stereoDraw();
  const level = stereoEl('level').value;
  const choices = level === '1' ? ['Same molecule','Different molecules'] : level === '2' ? ['Identical','Enantiomers'] : ['Identical','Enantiomers','Diastereomers'];
  stereoEl('options').innerHTML = choices.map(c => `<button class="opt-btn" aria-pressed="false">${c}</button>`).join('');
  stereoEl('options').querySelectorAll('button').forEach(b => b.onclick = () => {
    stereoChoice = b.textContent;
    stereoEl('options').querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed',String(x===b)));
  });
  const onlyCenters = p.elements.every(e => e.startsWith('Center'));
  stereoEl('centers').hidden = !p.elements.length; // meso level: classify only
  stereoEl('centers').innerHTML = `<legend>${onlyCenters ? 'Which numbered centers have opposite configurations?' : 'Which numbered centers or double bonds have opposite configurations (R↔S or E↔Z)?'} Select all that apply; leave unchecked for none.</legend>` + p.elements.map((name,i)=>`<label><input type="checkbox" value="${i+1}"> ${name}</label>`).join('');
  stereoEl('feedback').textContent = '';
  stereoEl('hint-text').textContent = STEREO_HINTS[p.set];
  stereoEl('hint-text').hidden = true;
  stereoEl('check').disabled = false; stereoEl('hint').disabled = false;
  stereoEl('reveal').hidden = true; stereoEl('reveal').textContent = 'Show R/S labels';
  stereoEl('next').hidden = true;
  stereoEl('next').textContent = stereoIndex+1 === stereoQueue.length ? 'Finish level →' : 'Next pair →';
}
stereoEl('check').onclick = () => {
  if(stereoAnswered) return;
  if(!stereoChoice){stereoEl('feedback').textContent = 'Choose a relationship before checking your answer.';return;}
  stereoAnswered = true;
  const p = stereoQueue[stereoIndex];
  const expected = stereoEl('level').value === '1' ? (p.relation==='Identical' ? 'Same molecule' : 'Different molecules') : p.relation;
  const right = stereoChoice === expected;
  if(right && !stereoAssisted) stereoScore++;
  const selected = [...stereoEl('centers').querySelectorAll('input:checked')].map(x=>Number(x.value));
  const centersRight = JSON.stringify(selected) === JSON.stringify(p.changed);
  let elementsText;
  if(p.elements.length){
    const what = p.elements.every(e => e.startsWith('Center')) ? 'center' : 'center and double-bond';
    elementsText = `${centersRight ? `Your ${what} selections are correct.` : `Check your ${what} selections.`} Opposite configurations: ${p.changed.length ? p.changed.map(n=>p.elements[n-1].toLowerCase()).join(' and ') : 'none'}. ${p.labelsA.map((a,i)=>`${p.elements[i]}: ${a} in A → ${p.labelsB[i]} in B.`).join(' ')}`;
  } else {
    elementsText = `Structure A: ${p.labelsA.join(' and ')}${p.mesoA ? ' (meso)' : ''}. Structure B: ${p.labelsB.join(' and ')}${p.mesoB ? ' (meso)' : ''}.`;
  }
  stereoEl('feedback').textContent = `${right ? 'Correct' : 'Not quite'} — ${expected}. ${stereoDetail(p)} ${elementsText}${stereoAssisted ? ' Hint used; recorded as assisted.' : ''}`;
  progress.log.push({t:Date.now(),c:'stereopairs',g:null,s:p.id,ok:right,gu:stereoAssisted});
  saveProgress();
  stereoEl('status').textContent = `Pair ${stereoIndex+1} of ${stereoQueue.length} · ${stereoScore} classifications correct without hints`;
  stereoEl('options').querySelectorAll('button').forEach(b=>{
    b.disabled=true;
    b.classList.toggle('correct', b.textContent===expected);
    b.classList.toggle('wrong', b.textContent===stereoChoice && !right);
  });
  stereoEl('centers').querySelectorAll('input').forEach(b=>b.disabled=true);
  stereoEl('check').disabled = true; stereoEl('hint').disabled = true;
  stereoEl('reveal').hidden = false; stereoEl('next').hidden = false;
};
stereoEl('hint').onclick = () => {stereoAssisted = true; stereoEl('hint-text').hidden = false;};
stereoEl('reveal').onclick = () => {
  stereoRevealed = !stereoRevealed; stereoDraw();
  stereoEl('reveal').textContent = stereoRevealed ? 'Hide R/S labels' : 'Show R/S labels';
};
stereoEl('next').onclick = () => {
  if(stereoComplete){stereoStart();return;}
  if(!stereoAnswered) return;
  if(stereoIndex+1 < stereoQueue.length){stereoIndex++;stereoRender();stereoEl('stem').focus();return;}
  stereoEl('feedback').textContent = `Level complete: ${stereoScore} of ${stereoQueue.length} classifications correct without hints. Choose another level above or practice this level again.`;
  stereoEl('next').textContent = 'Practice this level again';
  stereoComplete = true;
};
stereoEl('level').onchange = stereoStart;
