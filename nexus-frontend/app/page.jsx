'use client';
import { isLoggedIn, getUser } from '@/lib/auth';
import { useEffect, useRef } from 'react';
import { useRouter } from 'next/navigation';
import OrcaLogo from '@/components/OrcaLogo';

const CSS = `
.hero-page{height:100%}
#introEl{position:fixed;inset:0;z-index:10;background:#000;display:flex;flex-direction:column;align-items:center;justify-content:center;transition:opacity 1s ease;pointer-events:none}
#introEl.hide{opacity:0}
.intrologo{width:150px;height:150px;opacity:0;transform:scale(.85);animation:logoIn 1.5s cubic-bezier(.2,.7,.2,1) .2s forwards;filter:drop-shadow(0 0 30px rgba(34,224,255,.35))}
.introword{font-family:'Inter';font-weight:800;font-size:clamp(52px,13vw,142px);line-height:.9;letter-spacing:-.02em;position:relative;margin-top:8px}
.introword span{display:inline-block;opacity:0;transform:translateY(28px);animation:letIn .7s cubic-bezier(.2,.75,.2,1) forwards}
.introword .fill{background:linear-gradient(100deg,#fff,#22E0FF 55%,#A855F7);-webkit-background-clip:text;background-clip:text;color:transparent}
.introsub{position:absolute;right:-2px;bottom:-15px;font-family:'JetBrains Mono';font-size:clamp(11px,2.2vw,15px);letter-spacing:.12em;opacity:0;animation:fadeIn .9s ease 1.6s forwards}
.introsub .br{color:var(--violet)}.introsub .n{color:var(--cyan)}.introsub .v{color:#fff}
.heroC{position:fixed;inset:0;z-index:5;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:24px;opacity:0;transition:opacity 1.2s ease .4s}
.heroC.on{opacity:1}
.badge{display:inline-flex;align-items:center;gap:9px;padding:8px 16px;border-radius:100px;background:var(--glass);border:1px solid rgba(255,255,255,.1);backdrop-filter:blur(14px);font-family:'JetBrains Mono';font-size:11px;letter-spacing:.13em;color:#cdd5e3;text-transform:uppercase;margin-bottom:28px}
.badge .d{width:7px;height:7px;border-radius:50%;background:var(--cyan);box-shadow:0 0 12px var(--cyan);animation:pulse 2s infinite}
.htitle{font-weight:800;font-size:clamp(34px,6.2vw,72px);line-height:1.05;letter-spacing:-.02em;max-width:15ch;background:linear-gradient(180deg,#fff 55%,#aeb8cc 100%);-webkit-background-clip:text;background-clip:text;color:transparent}
.hsub{margin-top:22px;font-size:clamp(14px,2.3vw,17px);color:var(--dim);max-width:54ch;line-height:1.65}.hsub b{color:#dfe5ef;font-weight:500}
.btns{margin-top:42px;display:flex;gap:15px;flex-wrap:wrap;justify-content:center}
.btn{font-family:'Inter';font-weight:600;font-size:14px;padding:15px 30px;border-radius:100px;cursor:pointer;transition:transform .3s,box-shadow .3s;border:1px solid transparent;display:inline-flex;align-items:center;gap:10px}
.btn-primary{background:linear-gradient(180deg,#fff,#e6ebf3);color:#08111F;box-shadow:0 10px 30px rgba(120,220,255,.18)}
.btn-primary:hover{transform:translateY(-2px);box-shadow:0 16px 44px rgba(120,220,255,.34)}
.btn-primary .o{width:20px;height:20px;border-radius:50%;background:#08111F;color:#22E0FF;display:grid;place-items:center;font-size:11px}
.btn-ghost{background:rgba(255,255,255,.02);border:1px solid rgba(255,255,255,.16);color:#e6ebf3;backdrop-filter:blur(10px)}
.btn-ghost:hover{border-color:rgba(255,255,255,.4);background:rgba(255,255,255,.06);transform:translateY(-2px)}
.storyC{position:fixed;inset:0;z-index:5;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:24px;opacity:0;pointer-events:none;transition:opacity .6s ease}
.storyC.on{opacity:1;pointer-events:auto}
.storyC .chapter{font-family:'JetBrains Mono';font-size:12px;letter-spacing:.32em;color:var(--cyan);margin-bottom:18px}
.storyC h1{font-weight:800;font-size:clamp(38px,7vw,84px);line-height:1.02;letter-spacing:-.02em;background:linear-gradient(180deg,#fff 55%,#c9a9ff 100%);-webkit-background-clip:text;background-clip:text;color:transparent}
.storyC p{margin-top:22px;font-size:clamp(14px,2.3vw,17px);color:var(--dim);max-width:52ch;line-height:1.65}
.cta-big{margin-top:44px;font-family:'Inter';font-weight:700;font-size:16px;padding:18px 42px;border-radius:100px;cursor:pointer;color:#06121C;background:linear-gradient(100deg,#22E0FF,#A855F7);border:none;box-shadow:0 14px 40px rgba(120,220,255,.3);transition:transform .3s,box-shadow .3s;display:inline-flex;align-items:center;gap:12px}
.cta-big:hover{transform:translateY(-3px);box-shadow:0 20px 54px rgba(168,85,247,.42)}
.flash{position:fixed;inset:0;z-index:20;background:#fff;opacity:0;pointer-events:none;transition:opacity .5s}
.heroNav{position:fixed;top:0;left:0;right:0;z-index:6;display:flex;align-items:center;justify-content:space-between;padding:18px 30px;opacity:0;transition:opacity 1s ease .8s}
.heroNav .brand{display:flex;align-items:center;gap:11px}
.heroNav .t1{font-family:'JetBrains Mono';font-size:9px;letter-spacing:.2em;color:var(--dim)}.heroNav .t2{font-weight:700;font-size:13px;letter-spacing:.05em}
.heroNav .status{display:flex;align-items:center;gap:8px;font-family:'JetBrains Mono';font-size:10px;letter-spacing:.16em;color:var(--green)}
.heroNav .status .d{width:6px;height:6px;border-radius:50%;background:var(--green);box-shadow:0 0 10px var(--green);animation:pulse 2s infinite}
.scrollhint{position:fixed;bottom:24px;left:50%;transform:translateX(-50%);z-index:6;font-family:'JetBrains Mono';font-size:10px;letter-spacing:.24em;color:var(--dim);text-transform:uppercase;opacity:0;transition:opacity 1s ease 1.4s;text-align:center}
.scrollhint .arrow{display:block;margin:8px auto 0;width:1px;height:24px;background:linear-gradient(var(--dim),transparent);animation:drop 1.8s ease infinite}
.progress{position:fixed;top:0;left:0;height:2px;z-index:9;background:linear-gradient(90deg,#22E0FF,#A855F7);width:0;box-shadow:0 0 10px rgba(34,224,255,.6)}
@keyframes logoIn{to{opacity:1;transform:scale(1)}}@keyframes letIn{to{opacity:1;transform:translateY(0)}}
@keyframes drop{0%{opacity:0;transform:translateY(-6px)}50%{opacity:1}100%{opacity:0;transform:translateY(6px)}}
`;

export default function HeroPage() {
  const router = useRouter();
  const refs = { intro: useRef(), hero: useRef(), story: useRef(), nav: useRef(), hint: useRef(), prog: useRef(), flash: useRef(), scene: useRef() };

  useEffect(() => {
    document.body.style.height = '260vh';
    const THREE = window.THREE;
    let raf, loops = [], scrollP = 0, mx = 0, my = 0;
    let renderer, scene, camera, group, clock, W = innerWidth, H = innerHeight;
    const RINGS = 42, SEG = 200;
    const fbm = (a, b, c) => Math.sin(a*1.7+c)*.5 + Math.sin(a*3.1-b*2+c*1.3)*.3 + Math.sin(a*5.7+b*1.4-c*.7)*.2;

    if (THREE && refs.scene.current) {
      scene = new THREE.Scene();
      camera = new THREE.PerspectiveCamera(55, W/H, .1, 200); camera.position.set(0,0,34);
      renderer = new THREE.WebGLRenderer({ canvas: refs.scene.current, alpha: true, antialias: true });
      renderer.setPixelRatio(Math.min(devicePixelRatio,2)); renderer.setSize(W,H);
      clock = new THREE.Clock(); group = new THREE.Group(); scene.add(group);
      const cC=new THREE.Color('#22E0FF'),cV=new THREE.Color('#A855F7'),cW=new THREE.Color('#fff');const baseR=12,band=4.5;
      for(let r=0;r<RINGS;r++){const fr=r/(RINGS-1),radius=baseR+fr*band-band/2;const pos=new Float32Array(SEG*3),col=new Float32Array(SEG*3);
        for(let s=0;s<SEG;s++){const th=(s/SEG)*Math.PI*2;pos[s*3]=Math.cos(th)*radius;pos[s*3+1]=Math.sin(th)*radius;pos[s*3+2]=0;
          const ty=(Math.sin(th)+1)/2,edge=cC.clone().lerp(cV,ty),c=cW.clone().lerp(edge,Math.pow(fr,.6));col[s*3]=c.r;col[s*3+1]=c.g;col[s*3+2]=c.b;}
        const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.BufferAttribute(pos,3));g.setAttribute('color',new THREE.BufferAttribute(col,3));
        const m=new THREE.LineBasicMaterial({vertexColors:true,transparent:true,opacity:.1+(1-fr)*.22,blending:THREE.AdditiveBlending,depthWrite:false});
        const loop=new THREE.LineLoop(g,m);loop.userData={radius,fr,seed:r*1.7};loops.push(loop);group.add(loop);}
    }

    const onMove = (e) => { mx = e.clientX/W-.5; my = e.clientY/H-.5; };
    const onResize = () => { W=innerWidth;H=innerHeight;if(camera){camera.aspect=W/H;camera.updateProjectionMatrix();renderer.setSize(W,H);} };
    const onScroll = () => {
      scrollP = Math.min(1, scrollY / (innerHeight * 1.2));
      if (refs.prog.current) refs.prog.current.style.width = (scrollP*100)+'%';
      const hero = refs.hero.current, story = refs.story.current, hint = refs.hint.current;
      if (!hero || !story) return;
      if (scrollP > 0.45) { hero.style.opacity='0'; hero.style.pointerEvents='none'; story.classList.add('on'); }
      else { hero.style.opacity = hero.classList.contains('on') ? String(1 - scrollP/0.45*0.9) : '0'; hero.style.pointerEvents='auto'; story.classList.remove('on'); }
      if (hint) hint.style.opacity = scrollP < 0.08 ? '1' : '0';
    };
    addEventListener('pointermove', onMove); addEventListener('resize', onResize); addEventListener('scroll', onScroll, { passive: true });

    const animate = () => {
      raf = requestAnimationFrame(animate);
      if (!renderer) return;
      const t = clock.getElapsedTime();
      for (const loop of loops) { const { radius, fr, seed } = loop.userData; const p = loop.geometry.attributes.position.array;
        for (let s=0;s<SEG;s++){const th=(s/SEG)*Math.PI*2;const spike=fbm(th*3,seed,t*1.1);const flow=fbm(th*1.3+seed,fr*4,t*.6);const amp=.5+fr*1.9;const rr=radius+spike*amp+flow*.8;p[s*3]=Math.cos(th)*rr;p[s*3+1]=Math.sin(th)*rr;}
        loop.geometry.attributes.position.needsUpdate=true; }
      group.rotation.x = -scrollP*1.15; group.position.y = -scrollP*6; group.rotation.z = t*.03;
      camera.position.x += (mx*5-camera.position.x)*.04; camera.position.y += (-my*5-camera.position.y)*.04; camera.lookAt(0,0,0);
      renderer.render(scene,camera);
    };
    animate();

    const t1 = setTimeout(() => { if(refs.scene.current) refs.scene.current.style.opacity='1'; }, 2600);
    const t2 = setTimeout(() => {
      refs.intro.current?.classList.add('hide');
      refs.hero.current?.classList.add('on');
      if (refs.nav.current) refs.nav.current.style.opacity='1';
      if (refs.hint.current) refs.hint.current.style.opacity='1';
    }, 3400);

    return () => {
      cancelAnimationFrame(raf); clearTimeout(t1); clearTimeout(t2);
      removeEventListener('pointermove', onMove); removeEventListener('resize', onResize); removeEventListener('scroll', onScroll);
      document.body.style.height = '';
      loops.forEach(l => { l.geometry.dispose(); l.material.dispose(); });
      if (renderer) renderer.dispose();
    };
  }, []);

  const startStory = () => {
    if (refs.flash.current) refs.flash.current.style.opacity = '1';
    let dest = '/login';
    if (isLoggedIn()) {
      const u = getUser();
      dest = (u && u.is_super_admin) ? '/tenants' : '/my-site';
    }
    setTimeout(() => router.push(dest), 520);
  };
  const scrollToStory = () => scrollTo({ top: innerHeight * 1.4, behavior: 'smooth' });

  return (
    <div className="hero-page">
      <style dangerouslySetInnerHTML={{ __html: CSS }} />
      <canvas id="scene" ref={refs.scene} style={{ opacity: 0, transition: 'opacity 1.8s ease' }} />
      <div className="flash" ref={refs.flash} />
      <div className="progress" ref={refs.prog} />

      <div id="introEl" ref={refs.intro}>
        <div className="intrologo"><OrcaLogo size={150} /></div>
        <div className="introword">
          <span className="fill" style={{ animationDelay: '.7s' }}>N</span>
          <span className="fill" style={{ animationDelay: '.8s' }}>E</span>
          <span className="fill" style={{ animationDelay: '.9s' }}>X</span>
          <span className="fill" style={{ animationDelay: '1s' }}>U</span>
          <span className="fill" style={{ animationDelay: '1.1s' }}>S</span>
          <div className="introsub">[ <span className="n">ORCA</span> <span className="v">2.0</span> <span className="br">]</span></div>
        </div>
      </div>

      <div className="heroNav" ref={refs.nav}>
        <div className="brand"><OrcaLogo size={38} /><div><div className="t1">NEXUS // ORCA 2.0</div><div className="t2">CLOUD PLATFORM</div></div></div>
        <div className="status"><span className="d" />SYSTEMS ONLINE</div>
      </div>

      <div className="heroC" ref={refs.hero}>
        <div className="badge"><span className="d" />Welcome to a new era of infrastructure</div>
        <h1 className="htitle">Technology that redefines how companies are born.</h1>
        <p className="hsub">Provision an entire company on infrastructure you own — <b>its own database, pods, subdomain, and security perimeter</b> — in under a minute, live.</p>
        <div className="btns">
          <button className="btn btn-primary" onClick={scrollToStory}>Initialize Platform <span className="o">▸</span></button>
          <button className="btn btn-ghost">See how it works</button>
        </div>
      </div>

      <div className="storyC" ref={refs.story}>
        <div className="chapter">YOUR STORY BEGINS</div>
        <h1>Build your company.</h1>
        <p>Name it. Deploy it. Watch a real isolated tenant assemble — database, pods, subdomain, security — live.</p>
        <button className="cta-big" onClick={startStory}>▸ Create your first tenant</button>
      </div>

      <div className="scrollhint" ref={refs.hint}>SCROLL TO EXPLORE<span className="arrow" /></div>
    </div>
  );
}
