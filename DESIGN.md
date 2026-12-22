# GOGLA design guide

## Colours

- Dark: #17171d
- Gold: #f3c84d (buttons, accents on dark)
- Gold dark: #7a5a0c (small text on light)
- Cream: #f7f6d9 (page background)
- Line: #e6e2d0

## Type

- Script tagline: Niconne
- Card headings and academy name: Outfit
- Section headings: Mada
- Body text and buttons: Roboto
- Load fonts from Google Fonts; CSP allows `fonts.googleapis.com` for styles and `fonts.gstatic.com` for font files.

## Layout

- Content width: 1180px
- Corner radius: 8px
- Breakpoints: 1100px (menu), 800px, 520px

## Components

- Reuse existing classes (.button, .card, .section, .eyebrow) before adding new ones.

## Motion

- Use native CSS and JavaScript in `static/js/motion.js`; no inline scripts or GSAP.
- Put .reveal on containers, not on cards that lift on hover.
- Respect reduced motion.
- Hero photo drift repeats two or more photos as needed, can be paused, and stops for reduced motion.
- Hero photos retain their aspect ratios and shrink towards the row's centre, including with reduced motion.
- No animation in the admin area.
