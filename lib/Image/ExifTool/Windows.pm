#------------------------------------------------------------------------------
# File:         Windows.pm
#
# Description:  Enumerate Windows file names without losing UTF-16 surrogate pairs
#------------------------------------------------------------------------------

package Image::ExifTool::Windows;
use strict;
use vars qw($VERSION);

$VERSION = '1.00';

my ($first, $next, $close);
if ($^O eq 'MSWin32') {
    if (eval { require Win32::API; require Win32API::File }) {
        $first = Win32::API->new('KERNEL32', 'FindFirstFileW', 'PP', 'N');
        $next  = Win32::API->new('KERNEL32', 'FindNextFileW', 'NP', 'I');
        $close = Win32::API->new('KERNEL32', 'FindClose', 'N', 'I');
    }
    # Retain the old behaviour on systems without the wide API bindings.
    require Win32::FindFile unless $first and $next and $close;
}

#------------------------------------------------------------------------------
# Perl's ANSI argv may turn a literal supplementary character into two '?'
# wildcards.  Recover it before globbing, without changing genuine wildcards
# or arguments read from -@ files.  Match from the end to skip perl.exe,
# interpreter options, the script name and any leading -config arguments.
sub RestoreFileNames($)
{
    my $args = shift;
    return unless defined &Win32::API::SafeReadWideCString;
    my $cmd = Win32::API->new('KERNEL32', 'GetCommandLineW', '', 'N') or return;
    my $split = Win32::API->new('SHELL32', 'CommandLineToArgvW', 'NP', 'N') or return;
    my $free = Win32::API->new('KERNEL32', 'LocalFree', 'N', 'N') or return;
    my $count = pack('V', 0);
    my $argv = $split->Call($cmd->Call(), $count) or return;
    eval {
        my $size = length pack('p', undef);
        my $ptrs = Win32::API::ReadMemory($argv, unpack('V', $count) * $size);
        my @ptrs = unpack($size == 8 ? 'Q*' : 'L*', $ptrs);
        my $i;
        for ($i=1; $i<=@$args and $i<@ptrs; ++$i) {
            next unless $$args[-$i] =~ /\?\?/ and $$args[-$i] !~ /^-/;
            my $arg = Win32::API::SafeReadWideCString($ptrs[-$i]);
            next unless defined $arg and utf8::is_utf8($arg);
            utf8::encode($arg);
            # Only replace an exact match apart from the lost surrogate pairs.
            (my $ansi = $arg) =~ s/[\xf0-\xf4][\x80-\xbf]{3}/??/g;
            $$args[-$i] = $arg if $ansi eq $$args[-$i];
        }
    };
    my $err = $@;
    $free->Call($argv);
    die $err if $err;
}

#------------------------------------------------------------------------------
# Inputs: 0) ExifTool ref, 1) UTF-8 search pattern (including directory),
#         2) optional wildcard to check against the long name (not the 8.3 alias)
# Returns: list of matching base names in UTF-8
sub FindFiles($$;$)
{
    my ($et, $pattern, $wildname) = @_;
    my $wide = $first && $next && $close;
    my $re;
    if (defined $wildname) {
        # Windows '?' matches one UTF-16 code unit, not one UTF-8 byte.
        if ($wide) {
            my $raw = $et->Decode($wildname, 'UTF8', undef, 'UTF16', 'II');
            $wildname = join '', map { chr } unpack('v*', $raw);
        }
        ($re = quotemeta $wildname) =~ s/\\\?/./g;
        $re =~ s/\\\*/.*/g;
    }
    unless ($wide) {
        my @files = map { $_->cFileName } Win32::FindFile::FindFile($pattern);
        return grep { not defined $re or /^$re$/i } @files;
    }
    # Both callers have already converted their arguments to UTF-8.
    local $$et{OPTIONS}{CharsetFileName} = 'UTF8';
    $pattern =~ tr(/)(\\);
    $et->EncodeFileName($pattern, 1) or die "Error encoding search pattern\n";
    # WIN32_FIND_DATAW: 11 DWORDs, then WCHAR cFileName[260], cAlternateFileName[14]
    my $data = "\0" x 592;
    my $handle = $first->Call($pattern, $data);
    if ($handle == -1) {
        return () if Win32::GetLastError() == 2; # ERROR_FILE_NOT_FOUND
        die "Error searching for files: $^E\n";
    }
    my @names;
    eval {
        do {
            my ($name) = $data =~ /^.{44}((?:..)*?)\0\0/s;
            # Exclude e.g. "a.jpg_original" from a search for "*.jpg".
            if (not defined $re or join('', map { chr } unpack('v*', $name)) =~ /^$re$/i) {
                push @names, $et->Decode($name, 'UTF16', 'II', 'UTF8');
            }
        } while ($next->Call($handle, $data));
        die "Error reading directory: $^E\n" unless Win32::GetLastError() == 18; # ERROR_NO_MORE_FILES
    };
    my $err = $@;
    $close->Call($handle);
    die $err if $err;
    return @names;
}

1;
