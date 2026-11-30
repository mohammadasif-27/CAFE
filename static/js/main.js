document.addEventListener('DOMContentLoaded', () => {
  const navToggle = document.querySelector('[data-nav-toggle]');
  const mobileNav = document.querySelector('[data-mobile-nav], .nav-menu.desktop-nav');
  const mobileNavLinks = mobileNav ? mobileNav.querySelectorAll('a') : [];
  const navLinks = document.querySelectorAll('.nav-link');
  const filterButtons = document.querySelectorAll('[data-filter]');
  const menuCards = document.querySelectorAll('.menu-card');
  const cartForms = document.querySelectorAll('form[data-cart-add]');
  const sections = document.querySelectorAll('section[id]');
  const lightbox = document.querySelector('[data-lightbox]');
  const lightboxImage = document.querySelector('[data-lightbox-image]');
  const lightboxCaption = document.querySelector('[data-lightbox-caption]');
  const galleryItems = document.querySelectorAll('[data-gallery-item]');
  const navbar = document.querySelector('.navbar');

  if (navToggle && mobileNav) {
    const closeMobileNav = () => {
      mobileNav.classList.remove('mobile-nav--open');
      mobileNav.classList.remove('is-open');
      navToggle.setAttribute('aria-expanded', 'false');
    };

    const openMobileNav = () => {
      mobileNav.classList.add('mobile-nav--open');
      mobileNav.classList.add('is-open');
      navToggle.setAttribute('aria-expanded', 'true');
    };

    navToggle.addEventListener('click', () => {
      if (mobileNav.classList.contains('mobile-nav--open')) {
        closeMobileNav();
      } else {
        openMobileNav();
      }
    });

    mobileNavLinks.forEach((link) => link.addEventListener('click', closeMobileNav));
  }

  navLinks.forEach((link) => {
    link.addEventListener('click', (event) => {
      const targetId = link.getAttribute('href');
      if (targetId.startsWith('#')) {
        event.preventDefault();
        document.querySelector(targetId).scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    });
  });

  filterButtons.forEach((button) => {
    button.addEventListener('click', () => {
      const filter = button.dataset.filter;
      filterButtons.forEach((btn) => btn.classList.remove('filter-button--active'));
      button.classList.add('filter-button--active');
      menuCards.forEach((card) => {
        const category = card.dataset.category.trim().toLowerCase().replace(/s$/, '');
        const normalizedFilter = filter.trim().toLowerCase().replace(/s$/, '');
        const matches = filter === 'all' || category === normalizedFilter;
        card.style.display = matches ? 'grid' : 'none';
      });
    });
  });

  const showToast = (message) => {
    const toast = document.createElement('div');
    toast.className = 'toast-message';
    toast.setAttribute('role', 'status');
    toast.textContent = message;
    document.body.appendChild(toast);
    setTimeout(() => toast.classList.add('toast-message--visible'), 10);
    setTimeout(() => {
      toast.classList.remove('toast-message--visible');
      setTimeout(() => toast.remove(), 300);
    }, 1800);
  };

  cartForms.forEach((form) => {
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const button = form.querySelector('button[type="submit"]');
      if (!button || button.disabled) return;

      const originalText = button.textContent;
      button.disabled = true;
      button.classList.add('button-clicked');

      try {
        const response = await fetch(form.action, {
          method: 'POST',
          body: new FormData(form),
          credentials: 'same-origin',
          headers: {
            'X-Requested-With': 'XMLHttpRequest',
            'Accept': 'application/json',
          },
        });

        if (response.redirected) {
          window.location.assign(response.url);
          return;
        }

        const result = await response.json();
        if (!response.ok || !result.success) {
          throw new Error(result.message || 'Could not add this item to your cart.');
        }

        document.querySelectorAll('[data-cart-count]').forEach((count) => {
          count.textContent = result.cart_quantity;
        });
        showToast(result.message);
      } catch (error) {
        showToast(error.message || 'Could not add this item to your cart. Please try again.');
      } finally {
        button.disabled = false;
        button.classList.remove('button-clicked');
        button.textContent = originalText;
      }
    });
  });

  const sectionObserver = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      const id = entry.target.id;
      const activeLink = document.querySelector(`.nav-link[href="#${id}"]`);
      if (activeLink) {
        if (entry.isIntersecting) {
          navLinks.forEach((link) => link.classList.remove('nav-link--active'));
          activeLink.classList.add('nav-link--active');
        }
      }
    });
  }, { threshold: 0.55 });
  sections.forEach((section) => sectionObserver.observe(section));

  const pageObserver = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (entry.isIntersecting) {
        entry.target.classList.add('animate-visible');
      }
    });
  }, { threshold: 0.2 });

  document.querySelectorAll('.animate-on-scroll').forEach((element) => pageObserver.observe(element));

  const onScroll = () => {
    if (window.scrollY > 20) {
      navbar.classList.add('navbar--scrolled');
    } else {
      navbar.classList.remove('navbar--scrolled');
    }
  };
  if (navbar) {
    window.addEventListener('scroll', onScroll);
    onScroll();
  }

  const openLightbox = (imageUrl, captionText) => {
    lightboxImage.src = imageUrl;
    lightboxImage.alt = captionText;
    lightboxCaption.textContent = captionText;
    lightbox.classList.add('lightbox--open');
    document.body.style.overflow = 'hidden';
  };

  const closeLightbox = () => {
    lightbox.classList.remove('lightbox--open');
    document.body.style.overflow = '';
  };

  galleryItems.forEach((item) => {
    item.addEventListener('click', () => {
      openLightbox(item.dataset.image, item.dataset.caption);
    });
  });

  lightbox.addEventListener('click', (event) => {
    if (event.target === lightbox || event.target.closest('.lightbox__close')) {
      closeLightbox();
    }
  });

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && lightbox.classList.contains('lightbox--open')) {
      closeLightbox();
    }
  });

  // Password visibility toggle used on auth forms
  const passwordToggles = document.querySelectorAll('.password-toggle');
  passwordToggles.forEach((btn) => {
    btn.addEventListener('click', (e) => {
      const parent = btn.closest('div') || btn.parentElement;
      const input = parent.querySelector('input[type="password"], input[type="text"]');
      if (!input) return;
      if (input.type === 'password') {
        input.type = 'text';
        btn.textContent = 'Hide';
        btn.setAttribute('aria-pressed', 'true');
      } else {
        input.type = 'password';
        btn.textContent = 'Show';
        btn.setAttribute('aria-pressed', 'false');
      }
    });
  });
});