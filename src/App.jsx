
import FileUploader from "./components/FileUploader";
import "./App.css";

function App() {
  return (
    <div className="app">
      <header className="navbar">
        <a className="brand" href="/">
          <span className="brand-icon">C</span>
          ConvertHub
        </a>

        <nav>
          <a href="#converter">Converter</a>
          <a href="#features">Features</a>
          <a href="#about">About</a>
        </nav>

        <button className="premium-button">Go Premium</button>
      </header>

      <main>
        <section className="hero">
          <span className="hero-label">SIMPLE. FAST. SECURE.</span>

          <h1>
            Convert your files.
            <br />
            <span>Without the hassle.</span>
          </h1>

          <p>
            One simple place to convert documents, images, and
            spreadsheets into the formats you need.
          </p>
        </section>

        <section id="converter">
          <FileUploader />
        </section>

        <section id="features" className="features">
          <h2>Everything you need to convert files</h2>

          <div className="feature-grid">
            <article className="feature-card">
              <span>⚡</span>
              <h3>Simple conversion</h3>
              <p>Choose your file and select the format you need.</p>
            </article>

            <article className="feature-card">
              <span>🔒</span>
              <h3>Privacy focused</h3>
              <p>We're building secure file handling and automatic cleanup.</p>
            </article>

            <article className="feature-card">
              <span>📱</span>
              <h3>Works everywhere</h3>
              <p>A responsive experience for desktop and mobile.</p>
            </article>
          </div>
        </section>
      </main>

      <footer id="about">
        © 2026 ConvertHub. All rights reserved.
      </footer>
    </div>
  );
}

export default App;
