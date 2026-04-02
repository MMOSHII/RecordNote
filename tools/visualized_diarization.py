import os
import json
import textwrap
import argparse
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.patches as patches

def load_transcript_vizualize(file_path):
    """Loads transcript data from a JSON file."""
    with open(file_path, 'r') as f:
        return json.load(f)

def extract_records(data):
    """Extracts valid records into a Pandas DataFrame."""
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError:
            print("Error: The provided string is not valid JSON.")
            return pd.DataFrame()

    records = []
    for item in data:
        if item.get('start') is not None and item.get('end') is not None and item.get('speaker') is not None:
            records.append({
                'start': item['start'], 
                'end': item['end'], 
                'speaker': item['speaker'], 
                'text': item.get('text', '')
            })
    return pd.DataFrame(records)

def generate_timeline(df, output_path, speaker_names=None):
    """Generates and saves the timeline plot from the DataFrame."""
    if df.empty:
        print("No valid transcript data found.")
        return

    # Default speaker names if none are provided
    if speaker_names is None:
        speaker_names = ["Pearson 1", "Pearson 2", "Both"]

    max_time = df['end'].max()
    speakers = sorted(df['speaker'].unique())
    num_speakers = len(speakers)

    # Create a vertical timeline plot that scales with the length of the audio
    fig, ax = plt.subplots(figsize=(12, max(10, max_time * 0.4)))

    colors = {0: '#e6f2ff', 1: '#fff0e6', 2: '#e6ffe6'}
    edge_colors = {0: '#1f77b4', 1: '#ff7f0e', 2: '#2ca02c'}

    # Draw a central time line on the left side
    ax.vlines(x=-0.5, ymin=0, ymax=max_time, color='black', linewidth=2, zorder=1)

    # Plot each transcript segment as a box aligned to its exact time
    for _, row in df.iterrows():
        speaker = row['speaker']
        start = row['start']
        end = row['end']
        text = row['text']
        
        # Calculate box position
        x_pos = speaker
        y_pos = start
        width = 0.8
        height = max(end - start, 1.5)  # Enforce minimum height for short texts to fit
        
        # Draw the rectangle
        rect = patches.Rectangle(
            (x_pos - width/2, y_pos), width, height,
            linewidth=1.5, edgecolor=edge_colors.get(speaker, 'gray'),
            facecolor=colors.get(speaker, 'lightgray'), zorder=2
        )
        ax.add_patch(rect)
        
        # Add text inside the box
        wrapped_text = "\n".join(textwrap.wrap(text, width=35))
        ax.text(
            x_pos, y_pos + height/2, wrapped_text,
            ha='center', va='center', fontsize=9, zorder=3,
            color='black', wrap=True
        )
        
        # Add time ticks on the central line
        ax.hlines(y=start, xmin=-0.55, xmax=-0.45, color='black', zorder=2)
        ax.text(-0.6, start, f'{start:.1f}s', ha='right', va='center', fontsize=8)

    # Formatting the plot
    ax.set_ylim(max_time + 2, -2) # Invert Y axis so time 0 is at the top
    ax.set_xlim(-1.5, num_speakers)

    # Set X ticks to be speaker columns
    ax.set_xticks(speakers)
    
    # Safe speaker label generation in case of unexpected speaker IDs
    xticklabels = [f'Speaker {speaker_names[s]}' if s < len(speaker_names) else f'Speaker {s}' for s in speakers]
    ax.set_xticklabels(xticklabels, fontsize=12, fontweight='bold')
    ax.xaxis.tick_top() # Put speaker labels on top

    ax.set_ylabel('Time (seconds)', fontsize=12)
    ax.set_title('Transcript Timeline', fontsize=16, pad=30)

    # Remove some spines for a cleaner look
    ax.spines['right'].set_visible(False)
    ax.spines['bottom'].set_visible(False)
    ax.spines['top'].set_visible(False)
    ax.grid(axis='y', linestyle='--', alpha=0.3)

    plt.tight_layout()
    
    # Ensure the output directory exists before saving
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    
    plt.savefig(output_path, dpi=150)
    print(f"Timeline successfully saved to: {output_path}")


def main():
    # Set up argument parsing for command-line execution
    parser = argparse.ArgumentParser(description="Generate a transcript timeline chart.")
    parser.add_argument('-i', '--input', type=str, default='output/tester.json', help='Path to input JSON file.')
    parser.add_argument('-o', '--output', type=str, default='output/transcript_timeline-tester.png', help='Path to save output PNG.')
    
    args = parser.parse_args()

    # 1. Load Data
    try:
        data = load_transcript(args.input)
    except FileNotFoundError:
        print(f"Error: The input file '{args.input}' was not found.")
        return
    except json.JSONDecodeError:
        print(f"Error: The input file '{args.input}' contains invalid JSON.")
        return

    # 2. Process Data
    df = extract_records(data)

    # 3. Generate Timeline
    generate_timeline(df, args.output)

if __name__ == "__main__":
    main()