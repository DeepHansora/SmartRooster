document.addEventListener("DOMContentLoaded", () => {
    // Confirm before destructive form submissions
    document.querySelectorAll("form[data-confirm]").forEach((form) => {
        form.addEventListener("submit", (event) => {
            const message = form.getAttribute("data-confirm") || "Are you sure?";
            if (!window.confirm(message)) {
                event.preventDefault();
            }
        });
    });

    // Prevent accidental duplicate form submissions
    document.querySelectorAll("form:not([data-no-disable])").forEach((form) => {
        form.addEventListener("submit", (event) => {
            if (event.defaultPrevented) {
                return;
            }
            const submitBtn = form.querySelector('button[type="submit"]');
            if (submitBtn && !submitBtn.disabled) {
                submitBtn.disabled = true;
                submitBtn.dataset.originalText = submitBtn.textContent || "";
                submitBtn.textContent = "Saving...";
            }
        });
    });
});
