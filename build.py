#!/usr/bin/env python3
"""Join intro.html + part1..3.html into one index.html.

Each part is a standalone page while it is being drawn, and the source of
truth stays that way: this script takes the four of them apart along the
seams they were built with and writes the joined site.  Run it after
editing any part.

    python3 build.py

The seams:
  * every part's CSS opens with a SHARED SKELETON block, identical in each,
    so only the first copy is kept and the bits that genuinely differ
    between parts (the colour the pinned area is painted) are re-emitted
    scoped to that part;
  * parts 1-3 already keep their whole implementation inside
    `const PARTn=(function(){ ... })();` and expose one small interface, so
    they move across untouched;
  * the intro was written before that shape existed, so its markup and CSS
    are scoped here and its own driver is swapped for the same interface.
"""

import io, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PARTS = ['part1', 'part2', 'part3']

TITLE = 'Is AI Really Stealing Our Jobs?'

# the union of what the four pages ask for, requested once
FONTS = ('https://fonts.googleapis.com/css2?'
         'family=Inter:ital,opsz,wght@0,14..32,400;0,14..32,500;0,14..32,600;'
         '1,14..32,400;1,14..32,600'
         '&family=Anonymous+Pro:wght@400;700&display=swap')

# the pinned area's colour is the one skeleton rule that differs by part
PIN = {'intro': '', 'part1': '#fff', 'part2': '#fff', 'part3': 'var(--blue)'}
STAGE = {'intro': '', 'part1': '', 'part2': '', 'part3': 'var(--blue)'}


def read(name):
    with io.open(os.path.join(HERE, name + '.html'), encoding='utf-8') as f:
        return f.read()


def between(text, open_tag, close_tag, name):
    a = text.index(open_tag) + len(open_tag)
    b = text.index(close_tag, a)
    return text[a:b]


def rules(css):
    """Split a stylesheet into (prelude, body-or-None) pieces, in order.

    A piece with body None is a bare statement such as @import.  Nested
    blocks (@keyframes, @media) come back whole, body included, so the
    caller can leave them alone.
    """
    out, depth, start = [], 0, 0
    i = 0
    while i < len(css):
        c = css[i]
        if c == '{':
            if depth == 0:
                sel_end = i
            depth += 1
        elif c == '}':
            depth -= 1
            if depth == 0:
                out.append((css[start:sel_end], css[sel_end + 1:i]))
                start = i + 1
        elif c == ';' and depth == 0:
            out.append((css[start:i + 1], None))
            start = i + 1
        i += 1
    tail = css[start:]
    if tail.strip():
        out.append((tail, None))
    return out


#  selectors that belong to the page rather than to one part
GLOBAL = re.compile(r'^\s*(:root|\*|html|body|#sound)\b')
ATRULE = re.compile(r'^\s*@')
# the skeleton each part repeats; the merged page states it once
SKELETON = re.compile(r'^\s*(\.track|\.pin|\.stage)\s*$')


def scope(css, sel_prefix):
    """Prefix every rule in `css` with `sel_prefix`, leaving the page-wide
    ones and the skeleton alone.  Comments ride along with the rule that
    follows them."""
    out = []
    for sel, body in rules(css):
        if body is None:
            out.append(sel)
            continue
        lead = ''
        m = re.match(r'^((?:\s|/\*.*?\*/)*)', sel, re.S)
        if m:
            lead, sel = m.group(1), sel[m.end():]
        if ATRULE.match(sel):
            out.append(lead + sel + '{' + body + '}')
            continue
        if GLOBAL.match(sel) or SKELETON.match(sel):
            continue                      # stated once, in the skeleton below
        parts = [sel_prefix + ' ' + s.strip() for s in sel.split(',')]
        out.append(lead + ',\n'.join(parts) + '{' + body + '}')
    return ''.join(out)


def part_css(name):
    """A part's own rules: everything from its own banner onwards.

    Each part's stylesheet opens with the SHARED SKELETON banner and the
    rules under it, then a second banner introducing the part itself.
    Everything before that second banner is the skeleton, which the merged
    page states once.
    """
    css = between(read(name), '<style>', '</style>', name)
    marks = [m.start() for m in re.finditer(r'/\* ={10,}', css)]
    if len(marks) < 2:
        raise ValueError(name + ': expected a skeleton banner and a part banner')
    return css[marks[1]:].strip()


def part_body(name):
    src = read(name)
    body = src[src.index('</style>') + len('</style>'):src.index('<script>')]
    body = re.sub(r'<button id="sound".*?</button>', '', body, flags=re.S)
    return body.strip()


def block_end(src, start):
    """Index just past the `})();` closing the IIFE that opens at `start`.

    Several parts build their artwork in nested IIFEs of their own, so the
    first `})();` after the opening is usually one of those: the bracket
    depth has to be tracked, skipping strings and comments.
    """
    i, depth, n = start, 0, len(src)
    while i < n:
        c = src[i]
        if c in '"\'`':
            q, i = c, i + 1
            while i < n and src[i] != q:
                i += 2 if src[i] == '\\' else 1
        elif c == '/' and src[i + 1:i + 2] == '/':
            i = src.find('\n', i)
            if i == -1:
                break
        elif c == '/' and src[i + 1:i + 2] == '*':
            i = src.index('*/', i) + 1
        elif c in '([{':
            depth += 1
        elif c in ')]}':
            depth -= 1
            if depth == 0:                # the (function(){...}) has closed
                return src.index(';', i) + 1
        i += 1
    raise ValueError('unterminated block in ' + src[start:start + 60])


def strip_sound(js):
    """Remove a part's copy of the sound block; the page keeps one."""
    a = js.find('let actx=null')
    if a == -1:
        return js
    mark = '},{passive:true});\n});'
    b = js.index(mark, a) + len(mark)
    head = js.rfind('/* -', 0, a)        # the banner above it, if any
    if head != -1 and js.count('\n', head, a) < 3:
        a = head
    return js[:a] + js[b:]


def part_script(name):
    """A part, whole: its own prelude moved inside its own closure.

    Each part was written against its own helpers, and they are not quite
    the same from part to part -- part 2 rounds positions to a hundredth
    of a pixel where part 3 rounds to a tenth, part 1 carries the dither
    tables the others have no use for.  Left at the top level those would
    silently overwrite each other, so each part keeps the definitions it
    was drawn against, and only the handful the driver itself needs stay
    shared.
    """
    src = between(read(name), '<script>', '</script>', name)
    open_tag = 'const ' + name.upper() + '=(function(){'
    a = src.index(open_tag)
    head = strip_sound(src[:a]).replace("'use strict';", '', 1).strip()
    body = src[a:block_end(src, a)]
    i = len(open_tag)
    banner = ('/* ' + '=' * 70 + '\n   ' + name.upper() +
              '\n   ' + '=' * 70 + ' */\n')
    return banner + body[:i] + '\n' + head + '\n' + body[i:]


def shared_prelude():
    """Helpers and sound, taken from part 3 and kept once."""
    src = between(read('part3'), '<script>', '</script>', 'part3')
    a = src.index("'use strict';")
    b = src.index('/* ======================================================================\n   PART 3')
    return src[a:b].rstrip()


def intro_script():
    src = between(read('intro'), '<script>', '</script>', 'intro')
    a = src.index("'use strict';") + len("'use strict';")
    # the sound block is the shared one, already emitted above
    s0 = src.index('/* ------------------------------------------------------------------ sound */')
    s1 = src.index('/* --------------------------------------------------------------- timeline */')
    # its driver is replaced by the interface the shared one calls
    d0 = src.index('/* ------------------------------------------------------------------ drive */')
    body = src[a:s0] + src[s1:d0]
    body = body.replace("$('track')", "document.getElementById('intro')")
    return body.rstrip()


def main():
    css_parts = []
    for name in ['intro'] + PARTS:
        if name == 'intro':
            css_parts.append(
                '/* ======================================================================\n'
                '   INTRO.  Written before the parts settled on a shape, so its rules are\n'
                '   scoped to #intro here rather than in the file itself.\n'
                '   ====================================================================== */\n'
                + scope(between(read('intro'), '<style>', '</style>', 'intro'), '#intro'))
        else:
            css_parts.append(part_css(name))

    pin = []
    for name in ['intro'] + PARTS:
        if PIN[name]:
            pin.append('#%s .pin{background:%s}' % (name, PIN[name]))
        if STAGE[name]:
            pin.append('#%s .stage{background:%s}' % (name, STAGE[name]))

    bodies = []
    intro_markup = part_body('intro')
    intro_markup = intro_markup.replace('<div class="track" id="track">',
                                        '<section class="track" id="intro">', 1)
    if intro_markup.rstrip().endswith('</div>'):
        intro_markup = intro_markup.rstrip()[:-len('</div>')] + '</section>'
    bodies.append(intro_markup)
    for name in PARTS:
        bodies.append(part_body(name))

    scripts = [part_script(n) for n in PARTS]

    out = PAGE % {
        'title': TITLE,
        'fonts': FONTS,
        'pin': '\n'.join(pin),
        'css': '\n\n'.join(css_parts),
        'body': '\n\n'.join(bodies),
        'prelude': shared_prelude(),
        'intro': intro_script(),
        'parts': '\n\n'.join(scripts),
    }
    with io.open(os.path.join(HERE, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(out)
    print('index.html  %d bytes' % len(out.encode('utf-8')))


PAGE = '''<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>%(title)s</title>
<meta name="description" content="A scrollytelling look at whether AI is taking jobs, and at how far the data can actually answer that.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="%(fonts)s" rel="stylesheet">
<style>
/* ======================================================================
   SHARED SKELETON.  Every part is a fixed 1440x970 frame, pinned and
   scaled to fit the window, so every coordinate in the parts below is a
   literal Figma coordinate.
   ====================================================================== */
:root{--blue:#0052fe;--yellow:#e5ff50}
*{box-sizing:border-box}
html{scroll-behavior:auto}
body{margin:0;background:#fff;font-family:Inter,'Helvetica Neue',Arial,sans-serif;
     -webkit-font-smoothing:antialiased}
/* One pinned frame for the whole piece.  A sticky pin per part would hand
   over by sliding -- the part you are leaving rides up out of the window
   while the next climbs in behind it, and for a whole screen of scrolling
   there are two frames at once, which reads as two panels rather than one
   continuous thing.  Fixed frames, one shown at a time, hand over on the
   spot instead, so where consecutive parts draw the same picture (the bowl
   at the end of the intro and at the start of part 1) the join is
   invisible.  Each track is then only scroll length. */
.track{position:relative}
.pin{position:fixed;inset:0;overflow:hidden;display:flex;
     align-items:center;justify-content:center;visibility:hidden}
.track.on .pin{visibility:visible}
.stage{position:relative;width:1440px;height:970px;flex:none;overflow:hidden;
       transform-origin:center center}
#tail{height:100vh}
%(pin)s
#sound{position:fixed;right:18px;bottom:18px;z-index:10;appearance:none;cursor:pointer;
       font:400 13px/1 Inter,sans-serif;color:#000;background:rgba(255,255,255,.82);
       border:1px solid rgba(0,0,0,.25);border-radius:999px;padding:7px 13px}
#sound:hover{border-color:rgba(0,0,0,.5)}

/* The way back to the top, offered only once the piece has finished
   saying its piece.  It comes up from below like every other line here,
   and sits on the white sheet the citation ends on, so it is a solid
   blue pill rather than the white one the blue would have called for. */
#restart{position:fixed;left:50%%;bottom:40px;z-index:10;appearance:none;
         cursor:pointer;opacity:0;pointer-events:none;
         transform:translateX(-50%%) translateY(16px);
         font:600 16px/1 Inter,sans-serif;letter-spacing:-.2px;
         color:#fff;background:var(--blue);border:0;border-radius:999px;
         padding:15px 28px;
         transition:opacity .5s ease,transform .5s cubic-bezier(.22,1,.36,1)}
#restart.on{opacity:1;pointer-events:auto;transform:translateX(-50%%) translateY(0)}
#restart:hover{background:#003fc4}

%(css)s
</style>

%(body)s

<div id="tail"></div>

<button id="sound" type="button" aria-pressed="false">&#9834; sound off</button>
<button id="restart" type="button">Start over</button>

<script>
%(prelude)s

/* ======================================================================
   INTRO.  Scroll position alone drives this one -- it was drawn before the
   parts moved to a scene clock, and it reads well as it is, so it keeps
   its own behaviour behind the same interface.
   ====================================================================== */
const INTRO=(function(){
%(intro)s

function invalidate(){
  sc=Math.min(innerWidth/W,innerHeight/H);
  oy=(innerHeight-H*sc)/2;
  sweep.width=innerWidth; sweep.height=innerHeight;
  buildBands(innerWidth);
}
return {el:document.getElementById('intro'), stages:UNITS,
        locate:function(f){apply(f*UNITS);}, tick:tick, cap:cap,
        frame:apply, invalidate:invalidate};
})();

%(parts)s

/* ======================================================================
   SHARED DRIVER.  Scroll says which part and which scene the reader has
   reached; each scene then plays itself out on its own clock.
   ====================================================================== */
const PARTS=[INTRO,PART1,PART2,PART3];
/* A part's scroll length is its own height: the frame is fixed, so it needs
   no viewport of run-off at the end, and one part's last scene lands exactly
   where the next one's first begins.  The tail below the last track is what
   lets the page scroll far enough to finish it. */
function span(part){return part.el.offsetHeight;}
function layout(){
  const sc=Math.min(innerWidth/W,innerHeight/H);
  PARTS.forEach(function(part){
    const st=part.el.querySelectorAll('.stage');
    for(let i=0;i<st.length;i++)st[i].style.transform='scale('+sc+')';
    if(part.sweepSize)part.sweepSize(innerWidth,innerHeight);
    if(part.invalidate)part.invalidate();
    part.el.style.height=(part.stages*innerHeight)+'px';
  });
  measure();
}
/* whichever part the reader has reached is the one on screen */
let shown=null;
function show(){
  let a=PARTS[0];
  for(let i=0;i<PARTS.length;i++)if(scrollY>=PARTS[i].el.offsetTop-1)a=PARTS[i];
  if(a===shown)return;
  if(shown)shown.el.classList.remove('on');
  a.el.classList.add('on'); shown=a;
}
function measure(){
  PARTS.forEach(function(part){
    const range=span(part);
    part.locate(range>0?clamp((scrollY-part.el.offsetTop)/range,0,1):0);
  });
  show();
  restart.classList.toggle('on',ending());
}
/* ---- start over -------------------------------------------------------
   Offered from halfway through the last scene of the last part, which is
   where its closing line is fully up, and on through the tail below it.
   Every part reads its own state back from the scroll, and every cue
   re-arms once the story is behind it again, so putting the page back at
   the top is the whole of starting over.                              */
const restart=document.getElementById('restart');
function ending(){
  const last=PARTS[PARTS.length-1], range=span(last);
  return range>0&&scrollY>=last.el.offsetTop+range*((last.stages-.5)/last.stages);
}
restart.addEventListener('click',function(){
  scrollTo(0,0);
  measure();
  restart.blur();
});
/* ---- the hold: a scene that is still playing keeps the page where it is.
   A part the reader has left never holds, and neither does a part's last
   scene -- there the next part takes over.                             */
function limit(part){
  if(!part.cap)return null;
  const range=span(part), top=part.el.offsetTop;
  if(range<=0||scrollY<top||scrollY>top+range)return null;
  const c=part.cap();
  return (c==null||c>=1)?null:top+c*range;
}
function gate(){
  for(let i=0;i<PARTS.length;i++){
    const y=limit(PARTS[i]);
    if(y!=null&&scrollY>y+1){scrollTo(0,Math.round(y));return;}
  }
}
function held(){
  for(let i=0;i<PARTS.length;i++){
    const y=limit(PARTS[i]);
    if(y!=null&&scrollY>=y-1)return true;
  }
  return false;
}
/* a chained scene carries the page on by itself; the stage is pinned, so
   moving the scroll shows nothing -- it only hands over the clock */
function advance(){
  for(let i=0;i<PARTS.length;i++){
    const part=PARTS[i];
    if(!part.chain)continue;
    const range=span(part), top=part.el.offsetTop;
    if(range<=0||scrollY<top||scrollY>top+range)continue;
    const f=part.chain();
    if(f==null)continue;
    const y=Math.round(top+f*range);
    if(y>scrollY){scrollTo(0,y);measure();return;}
  }
}
function loop(now){
  PARTS.forEach(function(part){part.tick(now);});
  advance();
  gate();
  requestAnimationFrame(loop);
}
addEventListener('scroll',function(){gate();measure();},{passive:true});
addEventListener('wheel',function(e){if(e.deltaY>0&&held())e.preventDefault();},{passive:false});
addEventListener('touchmove',function(e){if(held())e.preventDefault();},{passive:false});
addEventListener('resize',layout);
layout(); label();
requestAnimationFrame(loop);
/* let the first frame settle before any note can fire */
requestAnimationFrame(function(){requestAnimationFrame(function(){silent=false;});});
</script>
</html>
'''

if __name__ == '__main__':
    sys.exit(main())
