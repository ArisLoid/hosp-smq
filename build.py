import os
import subprocess
import sys


def check_pyinstaller():
    try:
        import PyInstaller
        return True
    except ImportError:
        return False


def install_pyinstaller():
    print("正在安装 PyInstaller...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller"])


def build_exe():
    print("=" * 50)
    print("开始打包程序...")
    print("=" * 50)

    if not check_pyinstaller():
        print("PyInstaller 未安装，正在安装...")
        install_pyinstaller()

    main_file = "main.py"
    if not os.path.exists(main_file):
        print(f"错误: 找不到 {main_file} 文件")
        return False

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",
        "--windowed",
        "--name=医疗机构扫码工具",
        "--clean",
        "--noupx",
        main_file
    ]

    print(f"执行命令: {' '.join(cmd)}")
    
    try:
        subprocess.check_call(cmd)
        print("=" * 50)
        print("打包完成!")
        print("可执行文件位置: dist/医疗机构扫码工具.exe")
        print("=" * 50)
        return True
    except subprocess.CalledProcessError as e:
        print(f"打包失败: {e}")
        return False


def install_requirements():
    print("正在安装依赖...")
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"])
        print("依赖安装完成")
        return True
    except subprocess.CalledProcessError as e:
        print(f"依赖安装失败: {e}")
        return False


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="打包工具")
    parser.add_argument("--install", action="store_true", help="只安装依赖")
    parser.add_argument("--build", action="store_true", help="只打包程序")
    
    args = parser.parse_args()
    
    if args.install:
        install_requirements()
    elif args.build:
        build_exe()
    else:
        if install_requirements():
            build_exe()
