"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Icon } from "../Icon";
import styles from "./home.module.css";

const slides = [
  { art: "family", title: "Your ", emphasis: "Health,", line: "Our Priority", copy: "Everyday essentials for a healthier, happier you.", action: "Shop now", href: "/products" },
  { art: "wellness", title: "Small ", emphasis: "steps,", line: "daily care", copy: "Discover everyday care, one category at a time.", action: "Shop by category", href: "#categories" },
  { art: "skincare", title: "Your ", emphasis: "routine,", line: "made simple", copy: "Find your favourites and discover something new.", action: "Explore picks", href: "#featured" },
];

export function Hero({ deal, hasCategories }: { hasCategories: boolean; deal?: { name: string; discount: number; href: string } }) {
  const [index, setIndex] = useState(0);
  const [paused, pause] = useState(true);
  const [hover, setHover] = useState(false);
  const touch = useRef<number | null>(null);
  const slide = slides[index];

  useEffect(() => {
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => pause(motion.matches);
    update();
    motion.addEventListener("change", update);
    return () => motion.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    if (paused || hover) return;
    const timer = window.setInterval(() => {
      if (!document.hidden) setIndex(i => (i + 1) % slides.length);
    }, 6500);
    return () => window.clearInterval(timer);
  }, [paused, hover]);

  function select(next: number) {
    pause(true);
    setIndex((next + slides.length) % slides.length);
  }

  return <section className={styles.hero} aria-roledescription="carousel" aria-label="Store highlights"
    onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)}
    onFocus={event => { if (event.target.matches(":focus-visible")) pause(true); }}
    onTouchStart={event => { touch.current = event.touches[0].clientX; }}
    onTouchEnd={event => {
      if (touch.current === null) return;
      const delta = touch.current - event.changedTouches[0].clientX;
      touch.current = null;
      if (Math.abs(delta) > 55) select(index + Math.sign(delta));
    }}>
    {slides.map(({ art }, i) => <img key={art} src={`/home/${art}.webp`} alt=""
      className={styles.art} data-active={i === index} fetchPriority={i ? "low" : "high"} />)}
    <div className={styles.intro} aria-live={paused ? "polite" : "off"}>
      <h1>{slide.title}<em>{slide.emphasis}</em><br />{slide.line}</h1>
      <p>{slide.copy}</p>
      <div className={styles.benefits}><span><Icon name="shield"/>Secure sign-in</span><span><Icon name="spark"/>Clear pricing</span></div>
      <Link className={styles.cta} href={!hasCategories && slide.href === "#categories" ? "/products" : slide.href}>{slide.action} <Icon name="arrow"/></Link>
    </div>
    {deal && <Link className={styles.deal} href={deal.href} aria-label={`${deal.discount}% off ${deal.name}`}>
      <small>Featured offer</small><strong>{deal.discount}% off</strong>
      <span>{deal.name}</span><b>View deal <Icon name="arrow"/></b>
    </Link>}
    <div className={styles.controls}>
      <button aria-label={paused ? "Play slideshow" : "Pause slideshow"} onClick={() => pause(!paused)}>
        <svg viewBox="0 0 20 20" fill="currentColor" aria-hidden="true"><path d={paused ? "M5 3v14l12-7z" : "M5 3h4v14H5zm7 0h4v14h-4z"}/></svg>
      </button>
      {slides.map(({ art }, i) => <button key={art} className={styles.dot} aria-label={`Show slide ${i + 1}`}
        aria-pressed={i === index} onClick={() => select(i)} />)}
      <button aria-label="Previous slide" onClick={() => select(index - 1)}><Icon name="arrow" style={{transform:"rotate(180deg)"}}/></button>
      <button aria-label="Next slide" onClick={() => select(index + 1)}><Icon name="arrow"/></button>
    </div>
  </section>;
}
