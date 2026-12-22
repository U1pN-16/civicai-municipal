/* Friendly browser-side registration checks. The server repeats every check. */
(() => {
    const form = document.getElementById('authForm');
    if (!form) return;

    const username = document.getElementById('username');
    const email = document.getElementById('email');
    const password = document.getElementById('password');
    const confirmation = document.getElementById('confirm_password');
    const matchMessage = document.getElementById('passwordMatchMessage');
    const rules = document.querySelectorAll('[data-rule]');

    function passwordChecks(value) {
        return {
            length: value.length >= 10 && value.length <= 128,
            upper: /[A-Z]/.test(value),
            lower: /[a-z]/.test(value),
            number: /[0-9]/.test(value),
            special: /[^A-Za-z0-9]/.test(value),
            space: !/\s/.test(value)
        };
    }

    function updatePasswordRules() {
        const checks = passwordChecks(password.value);
        rules.forEach((item) => {
            const passed = checks[item.dataset.rule];
            item.classList.toggle('valid', passed);
            item.classList.toggle('invalid', password.value.length > 0 && !passed);
        });
        updatePasswordMatch();
    }

    function updatePasswordMatch() {
        if (!confirmation.value) {
            matchMessage.textContent = '';
            confirmation.setCustomValidity('');
            return;
        }
        const matches = password.value === confirmation.value;
        matchMessage.textContent = matches ? 'Passwords match.' : 'Passwords do not match.';
        matchMessage.classList.toggle('success-text', matches);
        matchMessage.classList.toggle('error-text', !matches);
        confirmation.setCustomValidity(matches ? '' : 'Passwords do not match.');
    }

    password.addEventListener('input', updatePasswordRules);
    confirmation.addEventListener('input', updatePasswordMatch);

    email.addEventListener('input', () => {
        email.setCustomValidity('');
    });

    form.addEventListener('submit', (event) => {
        const checks = passwordChecks(password.value);
        const allPassed = Object.values(checks).every(Boolean);
        if (!username.value.trim() || !email.value.trim() || !email.checkValidity() || !allPassed || password.value !== confirmation.value) {
            event.preventDefault();
            if (!username.value.trim()) username.setCustomValidity('Please enter a username.');
            else username.setCustomValidity('');
            if (!email.value.trim()) email.setCustomValidity('Please enter your email address.');
            else email.setCustomValidity('');
            if (!allPassed) password.setCustomValidity('Please meet all password requirements listed above.');
            else password.setCustomValidity('');
            if (password.value !== confirmation.value) confirmation.setCustomValidity('Passwords do not match.');
            form.reportValidity();
        }
    });

    [username, email, password, confirmation].forEach((field) => {
        field.addEventListener('input', () => field.setCustomValidity(''));
    });
})();
