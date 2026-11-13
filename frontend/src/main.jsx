import React from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

const modules = [
  'Water Quality Monitoring',
  'Actual Water Quality Assessment',
  'Prediction',
  'Alert',
  'Recommendation',
  'Treatment Evaluation',
  'Aerator Control',
];

function App() {
  return (
    <main>
      <header><span className="brand">Nitrá</span><span className="tag">II3120 · D3</span></header>
      <section className="hero">
        <p className="eyebrow">Development foundation</p>
        <h1>Dashboard dalam tahap pengembangan</h1>
        <p>Halaman ini hanya membuktikan frontend React bisa berjalan. Belum menampilkan pengukuran, prediksi, ataupun status perangkat yang sesungguhnya.</p>
      </section>
      <section className="panel"><h2>Modul layanan D2</h2><ul>{modules.map(name => <li key={name}><span>{name}</span><span className="pending">Belum diimplementasikan</span></li>)}</ul></section>
      <footer>Seluruh status implementasi akan diperbarui hanya setelah pengujian.</footer>
    </main>
  );
}

createRoot(document.getElementById('root')).render(<App />);
