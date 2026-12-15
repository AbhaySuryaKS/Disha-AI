import '@fontsource-variable/source-serif-4'
import '@fontsource/mukta/400.css'
import '@fontsource/mukta/600.css'
import '@fontsource/mukta/700.css'
import './globals.css'
import { Toaster } from 'sonner'
import { SessionProvider } from '@/lib/session'
import { ThemeProvider } from '@/lib/theme'
import Navbar from '@/components/Navbar'
import AuthGate from '@/components/AuthGate'

export const metadata = {
  title: 'DISHA AI',
  description: 'A personal CA that lives on your own financial data',
  icons: {
    icon: [
      { url: '/favicon.ico', sizes: 'any' },
      { url: '/logo.png', type: 'image/png' },
    ],
    shortcut: '/favicon.ico',
    apple: '/apple-icon.png',
  },
}

const THEME_INIT = `try{var t=localStorage.getItem('disha-theme')||(window.matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light');if(t==='dark'){document.documentElement.classList.add('dark');document.documentElement.dataset.theme='dark';document.documentElement.style.colorScheme='dark';}}catch(e){}`

export default function RootLayout({ children }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT }} />
      </head>
      <body>
        <ThemeProvider>
          <SessionProvider>
            <div className="shell">
              <Navbar />
              <main className="main">
                <AuthGate>{children}</AuthGate>
              </main>
            </div>
            <Toaster position="bottom-right" richColors />
          </SessionProvider>
        </ThemeProvider>
      </body>
    </html>
  )
}
