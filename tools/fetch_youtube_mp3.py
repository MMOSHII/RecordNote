from yt_dlp import YoutubeDL
from os.path import exists, join, splitext

import os
import ffmpeg



def fetch_youtube(url:str, filetype:str, directory:str = "output"):

    """
    Downloads a specific type of file (video, audio, or muted video)
    from the provided YouTube URL.

    Args:
        url (str): The URL of the YouTube video to be downloaded.
        filetype (str): Type of file to download - 'video', 'audio',
            or 'muted_video'.
        directory (str): The directory to download the file to.

    Returns:
        str: The filename of the downloaded file.
    """
    if directory and not exists(directory):
        os.makedirs(directory)

    if filetype == 'video':
        # Download video with audio
        outtmpl = join(directory, '%(title)s.%(ext)s')
        ydl_opts = {
            'format': 'best',
            'outtmpl': outtmpl,
            'noplaylist': True,
        }
    elif filetype == 'audio':
        # Download audio only
        outtmpl = join(directory, '%(title)s_audio.%(ext)s')
        ydl_opts = {
            'format': 'bestaudio/best',
            'outtmpl': outtmpl,
            'noplaylist': True,
        }
    elif filetype == 'mp3_audio':
        # Download audio as MP3
        outtmpl = join(directory, '%(title)s.%(ext)s')
        ydl_opts = {
            'format': 'bestaudio/best',
            'outtmpl': outtmpl,
            'postprocessors': [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'mp3',
                'preferredquality': '192',
            }],
            'noplaylist': True,
        }   
    elif filetype == 'muted_video':
        # Download video without audio
        outtmpl = join(directory, '%(title)s_mutedvideo.%(ext)s')
        ydl_opts = {
            'format': 'bestvideo',
            'outtmpl': outtmpl,
            'noplaylist': True,
        }
    else:
        raise ValueError(
            "Invalid filetype. Choose 'video', 'audio', or 'muted_video'."
        )

    with YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        downloaded_file = ydl.prepare_filename(info)

    return downloaded_file


def convert_mp3_to_wav(source_dir:str = "output", target_dir:str = "output", sample_rate:int = 24000):
    """
    Converts all MP3 files in the source directory to WAV files in the target directory
    with a sample rate of 24000 Hz and mono channel.
    """
    # Create the target directory if it does not exist
    if not exists(target_dir):
        os.makedirs(target_dir)

    for filename in os.listdir(source_dir):
        if filename.endswith('.mp3'):
            source_file = join(source_dir, filename)
            target_file = join(target_dir, splitext(filename)[0] + '.wav')

            try:
                # Convert MP3 to WAV using ffmpeg with specified sample rate and mono channel
                ffmpeg.input(source_file).output(target_file, ar=sample_rate, ac=1).run()
                print(f'Converted {filename} to WAV (24000 Hz, Mono)')
                print(f'Removing {filename} ...')
                os.remove("output/"+filename)
            except ffmpeg.Error as e:
                print(f'Error converting {filename}: {e}')




if __name__=="__main__":
    url = input("Masukan link (youtube) yang ingin di download: ")
    audio_file = fetch_youtube(url, 'mp3_audio')
    convert_mp3_to_wav()