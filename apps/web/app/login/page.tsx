'use client';
import { useEffect } from 'react';
import { useRouter } from 'next/navigation';

export default function Login() {
  const router = useRouter();

  useEffect(() => {
    router.replace('/');
  }, [router]);

  return (
    <main className="grid min-h-screen place-items-center p-4">
      <div className="card w-full max-w-sm space-y-4 text-center">
        <h1 className="text-xl font-semibold">Chế độ không cần đăng nhập</h1>
        <p className="text-sm text-zinc-500">Đang chuyển hướng về trang chủ...</p>
        <a href="/" className="btn btn-primary block w-full">Vào trang chủ</a>
      </div>
    </main>
  );
}
