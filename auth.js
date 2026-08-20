const API = "";

let selectedRole = "student";

// ---------- If already logged in, skip straight to the right dashboard ----------
(async function checkExistingSession(){
  try{
    const res = await fetch(API + '/api/auth/session');
    const data = await res.json();
    if(data.authenticated){
      window.location.href = data.user.role === 'teacher' ? '/' : '/student';
    }
  }catch(e){ /* backend offline - stay on the login page */ }
})();

// ---------- Role toggle (Student / Teacher) ----------
const roleStudent = document.getElementById('roleStudent');
const roleTeacher = document.getElementById('roleTeacher');
const idNumberLabel = document.getElementById('idNumberLabel');

function setRole(role){
  selectedRole = role;
  roleStudent.classList.toggle('active', role === 'student');
  roleTeacher.classList.toggle('active', role === 'teacher');
  idNumberLabel.textContent = role === 'teacher' ? 'Employee ID' : 'Roll Number';
}
roleStudent.addEventListener('click', () => setRole('student'));
roleTeacher.addEventListener('click', () => setRole('teacher'));

// ---------- Login / Signup mode toggle ----------
const modeLogin = document.getElementById('modeLogin');
const modeSignup = document.getElementById('modeSignup');
const panelLogin = document.getElementById('panelLogin');
const panelSignup = document.getElementById('panelSignup');

function setMode(mode){
  modeLogin.classList.toggle('active', mode === 'login');
  modeSignup.classList.toggle('active', mode === 'signup');
  panelLogin.classList.toggle('active', mode === 'login');
  panelSignup.classList.toggle('active', mode === 'signup');
}
modeLogin.addEventListener('click', () => setMode('login'));
modeSignup.addEventListener('click', () => setMode('signup'));

function setMsg(el, text, kind){
  el.textContent = text;
  el.className = 'inline-msg ' + (kind || '');
}

// ---------- Login ----------
document.getElementById('loginForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const msgEl = document.getElementById('loginMessage');
  const submitBtn = document.getElementById('loginSubmit');
  const username = document.getElementById('loginUsername').value.trim();
  const password = document.getElementById('loginPassword').value;

  submitBtn.disabled = true;
  setMsg(msgEl, 'Signing in...', '');
  try{
    const res = await fetch(API + '/api/auth/login', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({username, password, role: selectedRole})
    });
    const data = await res.json();
    if(data.ok){
      setMsg(msgEl, 'Success — redirecting...', 'ok');
      window.location.href = data.redirect;
    }else{
      setMsg(msgEl, data.error || 'Login failed.', 'bad');
    }
  }catch(err){
    setMsg(msgEl, 'Could not reach backend. Is app.py running?', 'bad');
  }
  submitBtn.disabled = false;
});

// ---------- Signup ----------
document.getElementById('signupForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const msgEl = document.getElementById('signupMessage');
  const submitBtn = document.getElementById('signupSubmit');
  const full_name = document.getElementById('signupFullName').value.trim();
  const id_number = document.getElementById('signupIdNumber').value.trim();
  const username = document.getElementById('signupUsername').value.trim();
  const password = document.getElementById('signupPassword').value;

  submitBtn.disabled = true;
  setMsg(msgEl, 'Creating account...', '');
  try{
    const res = await fetch(API + '/api/auth/signup', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({username, password, full_name, id_number, role: selectedRole})
    });
    const data = await res.json();
    if(data.ok){
      setMsg(msgEl, 'Account created — you can log in now.', 'ok');
      setMode('login');
      document.getElementById('loginUsername').value = username;
    }else{
      setMsg(msgEl, data.error || 'Could not create account.', 'bad');
    }
  }catch(err){
    setMsg(msgEl, 'Could not reach backend. Is app.py running?', 'bad');
  }
  submitBtn.disabled = false;
});
