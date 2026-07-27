'use client';
import { useEffect, useRef } from 'react';

// Glowing lightning-ring background. Uses window.THREE (loaded in layout).
export default function LightningRing({ opacity = 0.4, rings = 40, seg = 190, intensityRef = null }) {
  const canvasRef = useRef(null);

  useEffect(() => {
    const THREE = typeof window !== 'undefined' ? window.THREE : null;
    if (!THREE || !canvasRef.current) return;

    let W = window.innerWidth, H = window.innerHeight;
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(55, W / H, 0.1, 200);
    camera.position.set(0, 0, 34);
    const renderer = new THREE.WebGLRenderer({ canvas: canvasRef.current, alpha: true, antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(W, H);
    const clock = new THREE.Clock();
    const group = new THREE.Group();
    scene.add(group);

    const cC = new THREE.Color('#22E0FF'), cV = new THREE.Color('#A855F7'), cW = new THREE.Color('#fff');
    const baseR = 12, band = 4.5;
    const loops = [];
    for (let r = 0; r < rings; r++) {
      const fr = r / (rings - 1), radius = baseR + fr * band - band / 2;
      const pos = new Float32Array(seg * 3), col = new Float32Array(seg * 3);
      for (let s = 0; s < seg; s++) {
        const th = (s / seg) * Math.PI * 2;
        pos[s * 3] = Math.cos(th) * radius; pos[s * 3 + 1] = Math.sin(th) * radius; pos[s * 3 + 2] = 0;
        const ty = (Math.sin(th) + 1) / 2, edge = cC.clone().lerp(cV, ty), c = cW.clone().lerp(edge, Math.pow(fr, 0.6));
        col[s * 3] = c.r; col[s * 3 + 1] = c.g; col[s * 3 + 2] = c.b;
      }
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
      g.setAttribute('color', new THREE.BufferAttribute(col, 3));
      const m = new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.08 + (1 - fr) * 0.22, blending: THREE.AdditiveBlending, depthWrite: false });
      const loop = new THREE.LineLoop(g, m);
      loop.userData = { radius, fr, seed: r * 1.7 };
      loops.push(loop); group.add(loop);
    }

    const fbm = (a, b, c) => Math.sin(a * 1.7 + c) * 0.5 + Math.sin(a * 3.1 - b * 2 + c * 1.3) * 0.3 + Math.sin(a * 5.7 + b * 1.4 - c * 0.7) * 0.2;
    let mx = 0, my = 0, raf;
    const onMove = (e) => { mx = e.clientX / W - 0.5; my = e.clientY / H - 0.5; };
    const onResize = () => { W = innerWidth; H = innerHeight; camera.aspect = W / H; camera.updateProjectionMatrix(); renderer.setSize(W, H); };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('resize', onResize);

    const animate = () => {
      raf = requestAnimationFrame(animate);
      const t = clock.getElapsedTime();
      const boost = intensityRef && intensityRef.current ? intensityRef.current : 1;
      for (const loop of loops) {
        const { radius, fr, seed } = loop.userData;
        const p = loop.geometry.attributes.position.array;
        for (let s = 0; s < seg; s++) {
          const th = (s / seg) * Math.PI * 2;
          const spike = fbm(th * 3, seed, t * 1.1 * boost);
          const flow = fbm(th * 1.3 + seed, fr * 4, t * 0.6);
          const amp = (0.5 + fr * 1.9) * boost;
          const rr = radius + spike * amp + flow * 0.8;
          p[s * 3] = Math.cos(th) * rr; p[s * 3 + 1] = Math.sin(th) * rr;
        }
        loop.geometry.attributes.position.needsUpdate = true;
      }
      group.rotation.z = t * 0.03;
      camera.position.x += (mx * 4 - camera.position.x) * 0.04;
      camera.position.y += (-my * 4 - camera.position.y) * 0.04;
      camera.lookAt(0, 0, 0);
      renderer.render(scene, camera);
    };
    animate();

    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('resize', onResize);
      loops.forEach((l) => { l.geometry.dispose(); l.material.dispose(); });
      renderer.dispose();
    };
  }, [rings, seg, intensityRef]);

  return <canvas id="scene" ref={canvasRef} style={{ opacity }} />;
}
